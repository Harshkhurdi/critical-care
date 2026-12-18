"""Read the public JKMSCL tender table and preserve listing-only evidence."""

from collections import Counter, defaultdict
from datetime import date, datetime
import re
from urllib.parse import quote, unquote, urljoin, urlsplit
from zoneinfo import ZoneInfo

from .institutional_candidates import SUPPLEMENTAL, equipment_signals
from .listings import ListingAdapter, excluded_institution, stable_hash
from .tables import PublicTable
from .types import PageSpec

SOURCE_KEY = "jkmscl"
ORIGIN = "https://www.jkmsclbusiness.com"
LISTING = f"{ORIGIN}/tender.php"
HEADERS = ("Sno", "ENIT no", "Type", "Title", "Closing Date", "Link")
TENDER_TYPES = {
    "notice inviting bid",
    "notice inviting bid (nib)",
    "notice inviting tender",
    "invitation for bids (ifb)",
    "tender",
}
IST = ZoneInfo("Asia/Kolkata")
NUMERIC_DATE = re.compile(
    r":?\s*(?P<day>[0-9]{1,2})\s*[./-]\s*(?P<month>[0-9]{1,2})\s*[./-]\s*(?P<year>[0-9]{4})(?![0-9])"
)
HOURS = re.compile(r"(?:(?:-?\s*at|up\s*to)\s*)?([0-9]{2})([0-9]{2})\s*hrs\.?", re.I)
CIVIL_CLOCK = re.compile(r"(?:(?:-?\s*at|up\s*to)\s*)?([0-9]{1,2})[.:]([0-9]{2})\s*([AP])\.?M\.?", re.I)
DIRECT_DOCUMENT = re.compile(r"/(?:pdf|photos)/[^/\\?#%\x00-\x1f]+\.(?:pdf|jpg)", re.I)
STATE_TENDER_ID = re.compile(r"\b20[0-9]{2}_[A-Z][A-Z0-9]*_\d+_\d+\b", re.I)
AMENDMENT = re.compile(r"\b(?:corrigendum|addendum|amended|ammended|amendment|extension|cancellation|withdrawal)\b", re.I)
MACHINERY_REFERENCE = re.compile(r"NIT/JKMSCL/M&E/20\d{2}/\d{1,5}", re.I)
MACHINERY_PACKAGE = re.compile(
    r"E-BID FOR THE PROCUREMENT OF MACHINERY (?:&|AND) EQUIPMENTS?\.?", re.I,
)


class JKMSCLTable(PublicTable):
    def __init__(self):
        super().__init__("tenderTable")
        self.reference_spans: dict[int, int] = {}

    def handle_starttag(self, tag, attrs):
        super().handle_starttag(tag, attrs)
        if tag == "td" and self.depth == 1 and self.cell is not None and self.row is not None and len(self.row) == 1:
            span = dict(attrs).get("rowspan") or "1"
            if re.fullmatch(r"[1-9][0-9]?", span):
                self.reference_spans[id(self.cell)] = int(span)


def listed_closing(text: str) -> tuple[str | None, str | None]:
    numeric = NUMERIC_DATE.match(text)
    if not numeric:
        return None, None
    try:
        date = datetime(int(numeric["year"]), int(numeric["month"]), int(numeric["day"]))
    except ValueError:
        return None, None
    suffix = text[numeric.end():].strip()
    if not suffix:
        return date.date().isoformat(), None
    hours = HOURS.fullmatch(suffix)
    clock = CIVIL_CLOCK.fullmatch(suffix)
    if not hours and not clock:
        return None, None
    try:
        if hours:
            date = date.replace(hour=int(hours[1]), minute=int(hours[2]))
        elif 1 <= int(clock[1]) <= 12:
            hour = int(clock[1]) % 12 + (12 if clock[3].upper() == "P" else 0)
            date = date.replace(hour=hour, minute=int(clock[2]))
        else:
            return None, None
    except ValueError:
        return None, None
    return date.date().isoformat(), date.replace(tzinfo=IST).isoformat()


def document_url(listing_url: str, links: list[str]) -> str | None:
    if len(links) != 1 or not (href := links[0].strip()) or href == "#":
        return None
    try:
        document = urlsplit(urljoin(listing_url, href))
    except ValueError:
        return None
    path = unquote(document.path)
    if (document.scheme, document.netloc) != ("https", "www.jkmsclbusiness.com"):
        return None
    if document.query or document.fragment or not DIRECT_DOCUMENT.fullmatch(path):
        return None
    return f"{ORIGIN}{quote(path, safe='/')}"


def parse_jkmscl(html: str, page: PageSpec, *, as_of: date | None = None) -> list[dict]:
    table = JKMSCLTable()
    table.feed(html)
    table.close()
    if not table.closed or not table.rows or tuple(cell.text for cell in table.rows[0]) != HEADERS:
        raise ValueError("The JKMSCL tender table headers changed.")

    today = (as_of or datetime.now(IST).date()).isoformat()
    notices = []
    revisions = defaultdict(dict)
    reference = None
    carried_rows = 0
    for row in table.rows[1:]:
        if len(row) == 6:
            reference = re.sub(r"\s*/\s*", "/", row[1].text).strip() or None
            carried_rows = table.reference_spans.get(id(row[1]), 1) - 1
            source_reference = reference
            kind_text, title, closing, link = row[2:]
        elif len(row) in (2, 3, 4):
            source_reference = reference if carried_rows else None
            carried_rows = max(0, carried_rows - 1)
            kind_text, title = row[:2]
            closing = row[2] if len(row) == 4 else None
            link = row[-1] if len(row) > 2 else None
        else:
            raise ValueError("A JKMSCL tender table row has an unexpected layout.")
        if not kind_text.text or not title.text:
            raise ValueError("A JKMSCL tender table row is missing its type or title.")
        if excluded_institution(f"{source_reference or ''} {title.text}"):
            continue

        link_url = document_url(page.url, link.links if link else [])
        kind = kind_text.text.casefold()
        tender = kind in TENDER_TYPES
        date_text = closing.text if tender and closing else None
        date, clock = listed_closing(date_text) if date_text else (None, None)
        signals = equipment_signals(title.text, tender and link_url is not None)
        generic_machinery = bool(
            tender and link_url and link_url.lower().endswith(".pdf")
            and MACHINERY_REFERENCE.fullmatch(source_reference or "")
            and MACHINERY_PACKAGE.fullmatch(title.text)
        )
        if (
            tender and link_url and source_reference and "/criticalcare/" in source_reference.casefold()
            and not SUPPLEMENTAL.search(title.text)
            and re.search(r"\bmulti[ -]?channel monitors?\b", title.text, re.I)
            and "PATIENT_MONITORS" not in signals["categories"]
        ):
            signals = {"categories": [*signals["categories"], "PATIENT_MONITORS"]}
        if tender and source_reference:
            key = stable_hash(SOURCE_KEY, "tender", source_reference.upper())
        else:
            key = stable_hash(SOURCE_KEY, kind, source_reference or "", link_url or title.text)
        observation = {
            "key": key,
            "kind": "tender" if tender else "supplemental",
            "reference": source_reference,
            "url": link_url or page.url,
            **signals,
            "listed_end_date": date,
            "listed_end_date_text": date_text,
            "listed_closing": clock,
        }
        if state_ids := list(dict.fromkeys(value.upper() for value in STATE_TENDER_ID.findall(title.text))):
            observation["listed_state_tender_ids"] = state_ids
        if generic_machinery:
            observation["generic_machinery"] = True
            observation["listing_title"] = title.text
        if not tender:
            observation["notice_type"] = kind_text.text
            observation["listing_title"] = title.text
            if (source_reference and link_url and link_url.lower().endswith(".pdf")
                    and AMENDMENT.search(f"{kind_text.text} {title.text}")):
                revision = {"label": title.text, "url": link_url}
                is_extension = bool(re.search(r"\bextension\b", f"{kind_text.text} {title.text}", re.I))
                if is_extension:
                    revision["is_extension"] = True
                if closing and re.search(r"\b(?:corrigendum|extension|amendment)\b", kind_text.text, re.I):
                    # The register may show a newer date on a separate row.
                    # Keep the printed original deadline and the amendment
                    # citation separate until the signed PDF is reviewed.
                    revision_date, revision_clock = listed_closing(closing.text)
                    if revision_clock:
                        revision["listed_closing"] = revision_clock
                    elif revision_date and is_extension:
                        revision["listed_end_date"] = revision_date
                revisions[source_reference.upper()][link_url] = revision
        notices.append(observation)

    originals = [notice for notice in notices if notice["kind"] == "tender"]
    if not originals:
        raise ValueError("No original notices were found in the JKMSCL tender table.")
    counts = Counter(notice["reference"].upper() for notice in originals if notice["reference"])
    for original in originals:
        reference = (original["reference"] or "").upper()
        if counts[reference] == 1 and reference in revisions:
            links = [
                revision
                for url, revision in sorted(revisions[reference].items())
                if url != original["url"]
            ]
            if links:
                original["linked_notices"] = links
        if original.get("generic_machinery"):
            # Preserve historical citations without scheduling a new archive
            # backfill. Unknown dates and explicitly revised windows need review.
            review = not original["listed_end_date"] or original["listed_end_date"] >= today
            for revision in original.get("linked_notices", []):
                revised = revision.get("listed_closing") or revision.get("listed_end_date")
                if (revised and revised[:10] >= today) or (
                    not revised and revision.get("is_extension")
                ):
                    review = True
            if review:
                original["potential_medical"] = True
    return notices


class JKMSCLAdapter(ListingAdapter):
    def __init__(self):
        super().__init__(
            SOURCE_KEY,
            (PageSpec("tenders", 1, LISTING),),
            parse_jkmscl,
            "jkmscl-tender-table-v3",
            "Public JKMSCL tender table. Equipment candidates come from original listing titles. "
            "Generic machinery bids require checking the equipment schedule. "
            "Explicitly grouped first-party reference amendments are linked for document verification. "
            "State-portal identity and legal status require tender-level evidence.",
        )
