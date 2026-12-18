"""Read the official HITES archive group for the 2023 NCI-AIIMS procurements."""

from dataclasses import dataclass
from datetime import date, datetime
from hashlib import sha256
from io import BytesIO
import re
from pathlib import PurePosixPath
from time import monotonic
from urllib.parse import urlsplit
from zipfile import BadZipFile, ZipFile
from zoneinfo import ZoneInfo

from defusedxml.ElementTree import fromstring
from defusedxml.common import DefusedXmlException
from psycopg.types.json import Jsonb
import pymupdf

from critical_app.attachment_access import DOCUMENT_XML_LIMIT, WORD, reviewed_buyer_file
from critical_app.document_extract import MAX_DOCUMENT_BYTES, PDF_EXTRACTION_LOCK, equipment_category
from critical_app.documents import document_path, keep_original

from .hites import API_ORIGIN as ORIGIN, ARCHIVE_URL, ROBOTS
from .listings import stable_hash
from .public_http import check_robots, public_get
from .types import FetchError, FetchedPage


PARENT_ID = "1061"
RELATED_HOST_REVIEW = "RELATED_HOST_REVIEW"
PARENT_LABEL = "Bid Document"
PARENT_TITLE = (
    "Procurement of Various Medical Equipment for Department of Onco-Anaesthesia, "
    "Pain and Palliative Medicine and on behalf of NCI-AIIMS, Jhajjar-Campus"
)
HITES_PATH = re.compile(r"data/HITES/tenders/_[0-9]{1,20}\.(pdf|zip)")
GEM_ID = r"GEM/2023/B/[0-9]{7}"
FILE_REFERENCE = re.compile(r"GEM_2023_B_([0-9]{7})_[^/\\]{1,140}\.pdf")
REVIEWED_ROLE = {
    "4468": "tender_list", "4469": "bid_archive", "4906": "technical_amendment",
    "4907": "pre_bid_response", "4909": "pre_bid_response",
    **dict.fromkeys(("4552", "4630", "4777", "4867", "4910", "5088", "5190", "5191", "5231"), "dated_amendment"),
}
LIST_ROW = re.compile(
    rf"(?m)^([1-9][0-9]?)\n((?:[^\n]+\n){{1,4}}?)([1-9][0-9]{{0,5}})\n"
    rf"({GEM_ID})\n([0-9]{{2}}\.01\.2023)\n30\.01\.2023(?:\n|$)"
)
TECHNICAL_REFERENCE = re.compile(rf"\bRef\.:\s*GeM Bid No\s+({GEM_ID})\b", re.I)
AMENDMENT_TITLE = re.compile(r"(?im)^Amendment No\.\s*([1-9][0-9]?)\n(\d{2}\.\d{2}\.2023)$")
AMENDMENT_REFERENCE = re.compile(r"\bGEM/2023/\s*B/([0-9]{7})\b")
AMENDMENT_CLOCK = re.compile(r"(\d{2}[.\-]\d{2}[.\-]2023)\s*@\s*(\d{2}:\d{2})")
CANCELLATION = re.compile(r"^Tender cancelled due to\s+administrative reason\b", re.I)
DELIVERY_ROW = re.compile(
    r"(?m)^Consignee\nReporting/Officer/[^\n]*\n(?:[^\n]*\n){0,4}?"
    r"Address/[^\n]*\nQuantity/[^\n]*\nDelivery Days/[^\n]*\n[^\n]+\n"
    r"1\n([^\n]+)\n(110029,Ansari Nagar, New\nDelhi)\n([1-9][0-9]{0,5})\n([1-9][0-9]{0,3})$"
)
DELIVERY_TERMS = re.compile(
    r"(?im)^[ \t]*Part V: Required Terms of Delivery and Destination\s*\.\s*\n"
    r"Free Delivery at Consignee Site\s*\n"
    r"The Consignee details are as under but the supplier is required to deliver the goods at the designated site"
    r" in the floor and building of concerned Departments:\s*\n(The Director,)\s*\n"
    r"(National Cancer Institute\s*[–-]\s*AIIMS \(Jhajjar Campus\))\s*\n"
    r"(Badsha Village)\s*\n(Jhajjar, Haryana)\s*$"
)
IST = ZoneInfo("Asia/Kolkata")
ARCHIVE_LIMIT = 8 * 1024 * 1024
SPECIFICATION_BIDS = {"GEM/2023/B/3027660", "GEM/2023/B/3031158", "GEM/2023/B/3032607"}
ARCHIVE_CATEGORIES = {
    "defibrillator with cpr monitoring and transcutaneous pacing": "DEFIBRILLATORS",
    "high frequency ventilator": "VENTILATORS",
}


@dataclass(frozen=True)
class Original:
    name: str
    kind: str
    url: str
    body: bytes

    @property
    def digest(self):
        return sha256(self.body).hexdigest()

    def evidence(self):
        return {"name": self.name, "url": self.url, "sha256": self.digest, "byte_length": len(self.body)}


@dataclass(frozen=True)
class ArchiveReview:
    documents: tuple[dict, ...]
    lots: tuple[dict, ...]
    originals: tuple[Original, ...]
    parent_originals: tuple[Original, ...]


@dataclass(frozen=True, kw_only=True)
class ArchivePage(FetchedPage):
    review: ArchiveReview


def historical_day(value, pattern):
    day = datetime.strptime(value, pattern).date()
    if day.year != 2023:
        raise ValueError("An archive date left its reviewed historical year.")
    return day.isoformat()


def historical_clock(value, clock):
    day = date.fromisoformat(historical_day(value.replace(".", "-"), "%d-%m-%Y"))
    time = datetime.strptime(clock, "%H:%M:%S" if len(clock) == 8 else "%H:%M").time()
    return datetime.combine(day, time, tzinfo=IST).isoformat()


def pdf_contents(body):
    if not body.startswith((b"%PDF-", b"    %PDF-")):
        raise ValueError("An archive member does not have the expected PDF signature.")
    with PDF_EXTRACTION_LOCK, pymupdf.open(stream=body, filetype="pdf") as pdf:
        if pdf.needs_pass or not 1 <= len(pdf) <= 20:
            raise ValueError("An archive PDF is encrypted or too large to review.")
        pages = ["\n".join(line.strip() for line in page.get_text().splitlines() if line.strip()) for page in pdf]
        links = [(index, link["uri"]) for index, page in enumerate(pdf, 1)
                 for link in page.get_links() if link.get("uri")]
    if sum(map(len, pages)) > 160_000:
        raise ValueError("An archive PDF exceeds the text limit.")
    return pages, links


def archive_members(original, maximum):
    if not original.body.startswith(b"PK\x03\x04"):
        raise ValueError("The publisher file does not have a ZIP signature.")
    with ZipFile(BytesIO(original.body)) as archive:
        entries = archive.infolist()
        if not 1 <= len(entries) <= maximum or sum(item.file_size for item in entries) > ARCHIVE_LIMIT:
            raise ValueError("The expanded archive exceeds its reviewed member or byte limit.")
        names = {item.filename.casefold() for item in entries}
        if len(names) != len(entries):
            raise ValueError("The archive has duplicate member names.")
        result = []
        for item in entries:
            name = item.filename
            is_link = (item.external_attr >> 16) & 0o170000 == 0o120000
            if (PurePosixPath(name).name != name or "\\" in name or not name.isprintable()
                    or not name.lower().endswith(".pdf") or len(name) > 180 or is_link or item.flag_bits & 1
                    or not 0 < item.file_size <= MAX_DOCUMENT_BYTES):
                raise ValueError("An archive member has an unreviewed name, type or size.")
            with archive.open(item) as member:
                body = member.read(item.file_size + 1)
            if len(body) != item.file_size:
                raise ValueError("The archive member did not match its declared size.")
            result.append(Original(name, "pdf", original.url, body))
        return result


def tender_list(body):
    pages, _ = pdf_contents(body)
    text = "\n".join(pages)
    if "NCI-AIIMS, Jhajjar" not in text or "GeM Bid Number" not in text:
        raise ValueError("The tender list could not be attributed to NCI-AIIMS, Jhajjar.")
    lots = {}
    for number, name, quantity, reference, floated in LIST_ROW.findall(text):
        if reference in lots:
            raise ValueError("The tender list has duplicate GeM bid references.")
        lots[reference] = {"lot": int(number), "listed_item": " ".join(name.split()),
                           "quantity": int(quantity), "published": historical_day(floated, "%d.%m.%Y")}
    if sorted(lot["lot"] for lot in lots.values()) != list(range(1, 17)):
        raise ValueError("The tender list did not establish all sixteen bids.")
    return lots


def bid_original(original, lot_reference, lot):
    pages, links = pdf_contents(original.body)
    cover = pages[0]
    identity = re.search(rf"(?m)^Bid Number/[^\n]+\n({GEM_ID})\nDated/[^\n]*: (\d{{2}}-\d{{2}}-2023)$", cover)
    end = re.search(r"(?m)^Bid End Date/Time/[^\n]+\n(\d{2}-\d{2}-2023) (\d{2}:\d{2}:\d{2})$", cover)
    quantity = re.search(r"(?m)^Total Quantity/[^\n]+\n([1-9][0-9]{0,5})$", cover)
    item = re.search(r"(?m)^Item Category/[^\n]+\n((?:[^\n]+\n){1,3}?)Minimum Average Annual Turnover", cover)
    buyer = re.search(r"(?im)^Organisation Name/[^\n]+\nHll Infra Tech Services Limited$", cover)
    if (not all((identity, end, quantity, item, buyer)) or identity[1] != lot_reference
            or int(quantity[1]) != lot["quantity"] or historical_day(identity[2], "%d-%m-%Y") != lot["published"]):
        raise ValueError("A bid original did not match the tender list and its own labeled fields.")
    rows = [(index, match) for index, page in enumerate(pages, 1) for match in DELIVERY_ROW.finditer(page)]
    if len(rows) != 1 or int(rows[0][1][3]) != lot["quantity"]:
        raise ValueError("The bid's consignee allocation is missing or inconsistent.")
    index, row = rows[0]
    terms = [(page, url) for page, url in links if reviewed_buyer_file(url) == (lot_reference, "docx")]
    if len(terms) != 1:
        raise ValueError("The bid did not provide one buyer-terms link for its exact reference.")
    description = re.sub(r"\s*\(Q\d\)$", "", " ".join(item[1].split()))
    return {
        "original_deadline": historical_clock(*end.groups()), "purchased_item": description,
        "category": ARCHIVE_CATEGORIES.get(description.casefold()) or equipment_category(description), "pdf_consignee": {
            "page": index, "name": row[1], "address": " ".join(row[2].split()),
            "quantity": int(row[3]), "delivery_days": int(row[4]),
        }, "buyer_terms_link": {"page": terms[0][0], "url": terms[0][1]},
        "specification_links": [{"page": page, "url": url} for page, url in links
                                if urlsplit(url).netloc == "mkp.gem.gov.in"
                                and "/SpecificationDocument/" in urlsplit(url).path],
    }


def contractual_delivery(body):
    with ZipFile(BytesIO(body)) as archive:
        parts = [part for part in archive.infolist() if part.filename == "word/document.xml"]
        if len(parts) != 1 or parts[0].file_size > DOCUMENT_XML_LIMIT or parts[0].flag_bits & 1:
            raise ValueError("The buyer terms have an unreviewed document body.")
        root = fromstring(archive.read(parts[0]))
    if root.tag != WORD + "document":
        raise ValueError("The buyer terms have an unrecognized body.")
    paragraphs = ["".join(child.text or "" for child in part.iter(WORD + "t")).strip()
                  for part in root.iter(WORD + "p")]
    text = "\n".join(part for part in paragraphs if part)
    terms = DELIVERY_TERMS.search(text)
    if not terms:
        raise ValueError("The buyer terms did not establish the required delivery destination.")
    return {"section": "Part V, Required Terms of Delivery and Destination",
            "address": " ".join(terms.groups()), "region": "haryana",
            "has_price_schedule": "Price Schedule(s) as per prescribed format provided in the portal." in text}


def dated_amendments(original, references):
    pages, _ = pdf_contents(original.body)
    notice = AMENDMENT_TITLE.search(pages[0])
    if not notice or not all(value in pages[0] for value in (
        "NCI-AIIMS (Jhajjar Campus)", "Existing\nAmended as", "Bid End",
    )):
        raise ValueError("A dated amendment has an unreviewed heading.")
    published = historical_day(notice[2], "%d.%m.%Y")
    events = {}
    for index, page in enumerate(pages, 1):
        matches = list(AMENDMENT_REFERENCE.finditer(page))
        for position, match in enumerate(matches):
            reference = f"GEM/2023/B/{match[1]}"
            if reference not in references or reference in events:
                raise ValueError("A dated amendment has an unrelated or repeated bid reference.")
            row = page[match.end():matches[position + 1].start() if position + 1 < len(matches) else None]
            dates = AMENDMENT_CLOCK.findall(row)
            cancelled = len(dates) == 2 and CANCELLATION.match(AMENDMENT_CLOCK.sub("", row, count=2).strip())
            if len(dates) != 4 and not cancelled:
                raise ValueError("A dated amendment does not establish a bid-specific outcome.")
            events[reference] = {
                "number": int(notice[1]), "published": published, "page": index,
                "previous_deadline": historical_clock(*dates[0]),
                "revised_deadline": None if cancelled else historical_clock(*dates[2]),
                "action": "cancelled" if cancelled else "deadline_revised", "evidence": original.evidence(),
            }
    if not events:
        raise ValueError("A dated amendment has no reviewed bid rows.")
    return events


def read_official_files(rows, referer):
    identities = set()
    originals = {}
    documents = []
    for row in rows:
        parent, identity, label, path = (row.get(key) for key in ("tenderDTO", "id", "fileName", "fileUrl"))
        if (not isinstance(parent, dict) or parent.get("id") != PARENT_ID or parent.get("tenderNo") != PARENT_LABEL
                or " ".join(str(parent.get("name", "")).split()) != PARENT_TITLE
                or not isinstance(identity, str) or identity not in REVIEWED_ROLE or identity in identities
                or not isinstance(label, str) or not isinstance(path, str) or not (match := HITES_PATH.fullmatch(path))):
            raise ValueError("A document was not in the reviewed HITES publication group.")
        identities.add(identity)
        role = REVIEWED_ROLE[identity]
        kind = match[1]
        expected_kind, expected_label = {
            "bid_archive": ("zip", "bid document"), "tender_list": ("pdf", "tender list"),
            "technical_amendment": ("zip", "amendment"), "pre_bid_response": ("zip", "response to pre bid"),
            "dated_amendment": ("pdf", "amendment(?: no\\.?)? [1-9]"),
        }[role]
        if kind != expected_kind or not re.fullmatch(expected_label, " ".join(label.casefold().split())):
            raise ValueError("The HITES publication changed the document role or file type.")
        documents.append((identity, label, role, kind, ORIGIN + "/" + path))
    if identities != REVIEWED_ROLE.keys():
        raise ValueError("The HITES publication did not return every reviewed document.")
    for identity, label, role, kind, url in sorted(documents):
        check_robots(url, ROBOTS)
        allowed = {"application/pdf"} if kind == "pdf" else {"application/zip", "application/x-zip-compressed"}
        body = public_get(url, content_type=allowed | {"application/octet-stream"}, limit=ARCHIVE_LIMIT,
                          referer=referer)
        originals[identity] = (role, Original(f"{identity} {label.strip()}.{kind}", kind, url, body))
    return originals


def source_member_evidence(archive, member):
    return {**member.evidence(), "archive_sha256": archive.digest}


def inspect_archive(rows, referer, *, retrieve_reviewed_attachment=None):
    """Read the HITES group and use a separately authorized retriever for its GeM links."""
    from critical_app.attachments import attachment_route

    if retrieve_reviewed_attachment is None:
        raise FetchError(RELATED_HOST_REVIEW, "The historical HITES archive has GeM documents that require separate retrieval.")
    started = monotonic()
    try:
        raw = read_official_files(rows, referer)
        tender_ledger, bid_zip = raw["4468"][1], raw["4469"][1]
        listed = tender_list(tender_ledger.body)
        originals = [original for _, original in raw.values()]
        bids = {}
        for member in archive_members(bid_zip, 16):
            match = FILE_REFERENCE.fullmatch(member.name)
            reference = f"GEM/2023/B/{match[1]}" if match else None
            if reference not in listed or reference in bids:
                raise ValueError("The ZIP member names did not match the complete list of bids.")
            bids[reference] = bid_original(member, reference, listed[reference])
            bids[reference]["original"] = source_member_evidence(bid_zip, member)
            originals.append(member)
        if bids.keys() != listed.keys():
            raise ValueError("The ZIP did not contain the same bid set as the tender list.")

        dated, technical, responses = {}, {}, {}
        seen_dated = set()
        documents = []
        for identity, (role, original) in raw.items():
            document = {"publisher_file_id": identity, "role": role, **original.evidence()}
            if role == "dated_amendment" and original.digest not in seen_dated:
                seen_dated.add(original.digest)
                for reference, event in dated_amendments(original, listed).items():
                    dated.setdefault(reference, []).append(event)
            elif role in {"technical_amendment", "pre_bid_response"}:
                document["members"] = []
                for member in archive_members(original, 6):
                    originals.append(member)
                    pages, _ = pdf_contents(member.body)
                    filenames = FILE_REFERENCE.fullmatch(member.name)
                    reference = f"GEM/2023/B/{filenames[1]}" if filenames else None
                    exact = TECHNICAL_REFERENCE.search(pages[0])
                    evidence = source_member_evidence(original, member)
                    document["members"].append(evidence)
                    if role == "technical_amendment":
                        if not exact or exact[1].upper() != reference or reference not in listed:
                            raise ValueError("The technical amendment could not be attributed to the lot.")
                        technical.setdefault(reference, []).append(evidence)
                    elif reference in listed:
                        responses.setdefault(reference, []).append(evidence)
            documents.append(document)

        lots = []
        for reference, lot in sorted(listed.items(), key=lambda entry: entry[1]["lot"]):
            if monotonic() - started > 55:
                raise FetchError("TIMEOUT", "The HITES archive review reached its time limit.")
            bid = bids[reference]
            url = bid["buyer_terms_link"]["url"]
            terms = Original(f"{reference.replace('/', '_')} buyer terms.docx", "docx", url,
                             retrieve_reviewed_attachment(url))
            originals.append(terms)
            delivery = contractual_delivery(terms.body)
            delivery.update(terms.evidence(), quantity=lot["quantity"])
            specifications = []
            if reference in SPECIFICATION_BIDS:
                for link in bid["specification_links"]:
                    url = link["url"]
                    if attachment_route(url).role == "product_specification":
                        specification = Original(f"{reference.replace('/', '_')} specification.pdf", "pdf", url,
                                                 retrieve_reviewed_attachment(url))
                        originals.append(specification)
                        specifications.append(specification.evidence())
                        if reference == "GEM/2023/B/3032607":
                            pages, _ = pdf_contents(specification.body)
                            specification_text = " ".join(" ".join(pages).casefold().split())
                            if all(phrase in specification_text for phrase in (
                                "patient controlled analgesia pump", "detection of syringe size", "end of infusion",
                            )):
                                bid["category"] = "INFUSION_PUMPS"
            events = sorted(dated.get(reference, ()), key=lambda event: event["published"])
            if len({event["published"] for event in events}) != len(events):
                raise ValueError("The lot has conflicting dated amendment rows.")
            latest = events[-1] if events else None
            if latest and latest["action"] == "cancelled":
                outcome = "historical_cancelled"
                deadline = None
            else:
                if any(event["action"] == "cancelled" for event in events):
                    raise ValueError("The lot has a deadline revision after an explicit cancellation.")
                outcome = "historical_deadline_elapsed"
                deadline = latest["revised_deadline"] if latest else bid["original_deadline"]
            lots.append({
                **lot, **bid, "reference": reference, "delivery": delivery, "effective_deadline": deadline,
                "deadline_date": datetime.fromisoformat(deadline).date().isoformat() if deadline else None,
                "deadline_at": deadline, "legal_status": "cancelled" if not deadline else "unknown",
                "disposition": outcome, "chronology": events, "specifications": specifications,
                "technical_amendments": technical.get(reference, []),
                "pre_bid_responses_by_filename": responses.get(reference, []),
            })
    except (ValueError, RuntimeError, BadZipFile, DefusedXmlException, pymupdf.FileDataError) as error:
        raise FetchError("PARSE_ERROR", "The HITES archive could not be matched to its reviewed publication and bid structure.") from error
    return ArchiveReview(tuple(documents), tuple(lots), tuple(originals), (bid_zip, tender_ledger))


def persist_archive_originals(connection, review, parent_key):
    """Keep digest-addressed originals and legal evidence scoped to explicit publisher lots."""
    saved = {original.digest: original for original in review.originals}
    records = []
    for digest, original in sorted(saved.items()):
        connection.execute("SELECT pg_advisory_xact_lock(hashtextextended(%s,0))", (digest,))
        keep_original(document_path(digest), original.body)
        records.append((digest, original.kind, len(original.body), Jsonb({
            "fields": {}, "items": [], "notes": ["Historical HITES archive evidence. See the exact bid observations."],
        })))
    with connection.cursor() as cursor:
        cursor.executemany("""
            INSERT INTO document_files (digest,kind,bytes,findings)
            VALUES (%s,%s,%s,%s) ON CONFLICT (digest) DO NOTHING
        """, records)
        namespace, official_id = f"hites:{parent_key}", parent_key[:16]
        cursor.execute("""
            INSERT INTO tenders (identity_namespace,official_id,title,source_key,url)
            VALUES (%s,%s,%s,'hites',%s) ON CONFLICT (identity_namespace,official_id) DO NOTHING
        """, (namespace, official_id, PARENT_TITLE, ARCHIVE_URL))
        parent = cursor.execute("""
            SELECT id FROM tenders WHERE source_key='hites' AND identity_namespace=%s AND official_id=%s
        """, (namespace, official_id)).fetchone()
        if parent is None:
            raise FetchError("PARSE_ERROR", "The HITES archive group could not be linked to its own publication record.")
        parent_id, = parent
        cursor.executemany("""
            INSERT INTO tender_documents (tender_id,digest,filename,source_url,provenance)
            VALUES (%s,%s,%s,%s,'official_retrieval') ON CONFLICT DO NOTHING
        """, [(parent_id, original.digest, original.name, original.url) for original in review.parent_originals])
        lots = []
        for lot in review.lots:
            latest = lot["chronology"][-1] if lot["chronology"] else None
            original = latest["evidence"] if latest else lot["original"]
            lots.append((parent_id, lot["reference"], lot["listed_item"], lot["deadline_date"],
                         lot["deadline_at"], lot["legal_status"], original["url"], original["sha256"],
                         Jsonb({"publisher_lot_number": lot["lot"], "latest_event": latest,
                                "original": lot["original"], "chronology": lot["chronology"]})))
        cursor.executemany("""
            INSERT INTO tender_lots AS saved
                (tender_id, source_key, lot_key, lot_label, deadline_date, deadline_at, legal_status,
                 official_url, source_digest, observed_at, evidence)
            VALUES (%s,'hites',%s,%s,%s,%s,%s,%s,%s,statement_timestamp(),%s)
            ON CONFLICT (tender_id,source_key,lot_key) DO UPDATE SET
                lot_label=EXCLUDED.lot_label, deadline_date=EXCLUDED.deadline_date, deadline_at=EXCLUDED.deadline_at,
                legal_status=EXCLUDED.legal_status, official_url=EXCLUDED.official_url,
                source_digest=EXCLUDED.source_digest, observed_at=EXCLUDED.observed_at, evidence=EXCLUDED.evidence
            WHERE saved.observed_at <= EXCLUDED.observed_at
        """, lots)


def archive_observations(review, notice):
    parent = {
        **notice, "kind": "historical_archive", "official_archive_id": PARENT_ID, "archive_reviewed": True,
        "archive_files": list(review.documents),
    }
    lots = [{
        "key": stable_hash("hites", "archive", PARENT_ID, lot["reference"]),
        "kind": "historical_archive_bid", "listing_notice_id": PARENT_ID,
        "listing_title": lot["purchased_item"], "listing_section": "archive",
        "categories": [], "potential_medical": False, "reference": lot["reference"],
        "notice_url": ARCHIVE_URL, "url": lot["original"]["url"], "historical_evidence": lot,
    } for lot in review.lots]
    return [parent, *lots]


def archive_fingerprint(parent_body, review):
    digests = [sha256(parent_body).hexdigest(), *(item.digest for item in review.originals)]
    return stable_hash(*sorted(digests))
