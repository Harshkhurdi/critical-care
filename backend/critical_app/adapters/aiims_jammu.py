"""Public AIIMS Vijaypur tender and quotation registers under the existing source key."""

from dataclasses import replace
from datetime import datetime
from hashlib import sha256
import json
from pathlib import PurePosixPath
import re
from urllib.parse import quote, unquote, urljoin, urlsplit, urlunsplit
from zoneinfo import ZoneInfo

from psycopg.rows import tuple_row
from psycopg.types.json import Jsonb

from .institutional_candidates import NON_ACQUISITION, equipment_signals
from .listings import (
    GEM_ISSUER_REFERENCE, NIC_ISSUER_REFERENCE, ListingAdapter, bind_institutional_amendments,
    find_gem_issuer_record, find_nic_issuer_record, stable_hash,
)
from .public_http import check_robots, public_get
from .tables import PublicTable
from .types import FetchError, FetchedPage, PageSpec, PersistedPage

SOURCE = "aiims-jammu"
DIRECT_JAMMU_AUTOMATION_ENABLED = False
HOST = "www.aiimsjammu.edu.in"
ORIGIN = f"https://{HOST}"
IST = ZoneInfo("Asia/Kolkata")
SCOPES = (
    ("tenders", "tenders-new", "tablepress-2", ("Upload Date", "Title of Tender", "Download")),
    ("quotations", "all-quotations", "tablepress-7", ("Upload Date", "Title", "Download")),
    ("tender-archive", "open-tenders", "archive", ("Upload Date", "Title of Tender", "Download")),
    ("quotation-archive", "quotations", "archive", ("S.No", "Name", "Action")),
)
PAGES = tuple(PageSpec(key, index, f"{ORIGIN}/{path}/") for index, (key, path, _, _) in enumerate(SCOPES, 1))
GEM_ID = re.compile(r"(?<![\w/])" + GEM_ISSUER_REFERENCE.pattern + r"(?![\w/])", re.I)
ISSUER_ID = re.compile(
    r"\bAIIMS\s*/\s*JMU(?:\s*/\s*[A-Z0-9][A-Z0-9._-]*(?:[ \t]+[A-Z][A-Z0-9._-]*)*){1,5}"
    r"\s*/\s*(?:20)?[0-9]{2}(?:-[0-9]{2,4})?(?:\s*/\s*[A-Z][A-Z0-9._-]*){0,3}"
    r"\s*/\s*[0-9][A-Z0-9._-]*(?![\w/])", re.I,
)
LEGAL_NOTICE = r"corrigend(?:um|a)|addend(?:um|a)|extensions?|cancell?(?:ation|ed)|withdraw(?:al|n)"
SUPPLEMENTAL_START = re.compile(rf"^(?:(?:notice|publication)\s+(?:of|for)\s+)?(?:{LEGAL_NOTICE})\b", re.I)
NON_COMPETITIVE = re.compile(
    r"^(?:(?:publication|notice)\s+of\s+)?(?:call(?:ing)? for (?:comments|objections?)|"
    r"award(?: of contract)?|technical evaluation|technical bid evaluation|financial evaluation|pre[ -]bid meeting)\b"
    r"|\b(?:on (?:a )?proprietary basis|proprietary article certificate|PAC only)\b",
    re.I,
)
GENERIC_PACKAGE = re.compile(
    r"\b(?:equipment\s*/\s*items|(?:vital|essential) equipments?|equipments? for various departments|"
    r"ambulance equip(?:ment|ments)|equipments? (?:for|of) ambulance)\b", re.I,
)
HIGH_END_CLINICAL_MONITOR = re.compile(r"\bhigh[ -]end monitors?\b.*\b(?:CTVS|ICU|anaesthesiology|neurosurgery)\b", re.I)
GEM_MIRROR = re.compile(r"(?:^|[^a-z])gem[ _-]*bidd?ing[ _-]", re.I)
IDENTITY_PREFIX = "issuer-pdf:"
LISTING_SCOPE = (
    "Official institutional register. All rows are in the returned HTML; the displayed table pager "
    "is browser-side. Tender and quotation archives are separate checkpoints. Publication dates, "
    "links and notice types do not establish current eligibility, status or a delivery destination."
)
IDENTITY_SCOPE = "Exact issuer reference from the linked official original. Procurement fields are checked by the verification worker."


class JammuTable(PublicTable):
    """Keep link labels separate from the procurement title."""

    def __init__(self, table_id):
        super().__init__(table_id)
        self.labels = {}
        self.anchor = None
        self.title_parts = {}

    def handle_starttag(self, tag, attrs):
        if tag == "table" and not self.depth and self.table_id == "archive":
            if "tafe-table" in (dict(attrs).get("class") or "").split():
                attrs = [*attrs, ("id", "archive")]
        super().handle_starttag(tag, attrs)
        if tag == "a" and self.depth == 1 and self.cell is not None and dict(attrs).get("href"):
            self.anchor = []

    def handle_data(self, data):
        super().handle_data(data)
        if self.depth == 1 and self.cell is not None:
            if self.anchor is not None:
                self.anchor.append(data)
            else:
                self.title_parts.setdefault(id(self.cell), []).append(data)

    def handle_endtag(self, tag):
        if tag == "a" and self.anchor is not None and self.cell is not None:
            self.labels.setdefault(id(self.cell), []).append(" ".join("".join(self.anchor).split()))
            self.anchor = None
        super().handle_endtag(tag)


def attachment_url(value, base=ORIGIN):
    try:
        url = urlsplit(urljoin(base, value.strip()))
        path = unquote(url.path)
        if (
            (url.scheme, url.netloc) != ("https", HOST)
            or url.query or url.fragment or not path.isprintable()
            or any(c in path for c in ("\\", "?", "#", "%"))
            or not re.fullmatch(r"/wp-content/uploads/[0-9]{4}/(?:0[1-9]|1[0-2])/(?:[0-9]{2}/)?[^/]{1,240}", path)
            or PurePosixPath(path).name in {".", ".."}
        ):
            return None
        return urlunsplit(("https", HOST, quote(path, safe="/-._~"), "", ""))
    except (TypeError, ValueError):
        return None


def document_route(value):
    url = attachment_url(value)
    if not url:
        return None
    kind = PurePosixPath(urlsplit(url).path).suffix.lower().lstrip(".")
    return (url, kind) if kind in {"pdf", "csv", "xls", "xlsx"} else None


def references(text):
    for pattern in (GEM_ID, NIC_ISSUER_REFERENCE, ISSUER_ID):
        matches = {re.sub(r"\s*/\s*", "/", found.group()).upper() for found in pattern.finditer(text)}
        if matches:
            return sorted(matches)
    return []


def publication_date(value):
    for shape in ("%d.%m.%Y", "%d-%m-%Y", "%d/%m/%Y"):
        try:
            return datetime.strptime(value, shape).replace(tzinfo=IST).isoformat()
        except ValueError:
            continue
    return None


def links_in(table, cells):
    for cell in cells:
        labels = table.labels.get(id(cell), ())
        for index, href in enumerate(cell.links):
            yield href, labels[index] if index < len(labels) else ""


def parse_listing(html, page):
    scope = next(scope for scope in SCOPES if scope[0] == page.key)
    table = JammuTable(scope[2])
    table.feed(html)
    table.close()
    if not table.closed or not table.rows or tuple(cell.text for cell in table.rows[0]) != scope[3]:
        raise ValueError("AIIMS Jammu changed the expected procurement table.")
    notices = []
    for row in table.rows[1:]:
        if len(row) != 3:
            raise ValueError("An AIIMS Jammu notice row is malformed.")
        if row[0].text == "Previous Tenders" or row[2].text == "Previous Quotations":
            continue
        title = " ".join("".join(table.title_parts.get(id(row[1]), [])).split()) or row[1].text
        if not title or not row[2].links:
            raise ValueError("An AIIMS Jammu notice is missing its title or attachment.")
        date = publication_date(row[0].text)
        if scope[0] == "quotation-archive":
            tail_date = re.search(r"\b\d{1,2}[./-]\d{1,2}[./-]\d{4}\b\W*$", title)
            date = publication_date(tail_date.group().strip(" .,")) if tail_date else None
        official_links = [(attachment_url(href, page.url), label) for href, label in links_in(table, (row[2], row[1]))]
        primary = next((url for url, _ in official_links[:len(row[2].links)] if url), None)
        related = {}
        for url, label in official_links:
            if url and url != primary:
                related.setdefault(url, label or PurePosixPath(urlsplit(url).path).name)
        matches = references(title)
        supplemental = bool(SUPPLEMENTAL_START.search(title))
        non_competitive = bool(NON_COMPETITIVE.search(title))
        signals = {"categories": []}
        if primary and not supplemental and not non_competitive and not NON_ACQUISITION.search(title):
            signals = equipment_signals(title, True)
            if not signals["categories"] and (GENERIC_PACKAGE.search(title) or HIGH_END_CLINICAL_MONITOR.search(title)):
                signals["potential_medical"] = True
        notices.append({
            "key": primary or stable_hash(SOURCE, page.key, title),
            "kind": "supplemental" if supplemental else "non_competitive" if non_competitive else
                    "quotation" if "quotation" in page.key else "tender",
            "reference": matches[0] if len(matches) == 1 else None,
            "listing_title": title,
            "listed_references": matches,
            "date": date,
            "url": primary or page.url,
            "linked_notices": [{"url": url, "label": label} for url, label in related.items()],
            "unreviewed_related_count": sum(url is None for url, _ in official_links),
            **signals,
        })
    return notices


def identity_page(url):
    path = urlsplit(url).path
    route = document_route(url)
    if not route or route != (url, "pdf") or not GEM_MIRROR.search(PurePosixPath(path).name):
        return None
    digest = stable_hash(SOURCE, url)
    return PageSpec(IDENTITY_PREFIX + digest, 5 + int(digest[:7], 16), url)


def candidate(notice):
    return bool(notice["categories"] or notice.get("potential_medical"))


def legacy_payload(notice):
    return {"date": notice["date"], "title": notice["listing_title"]}


# Retain historical captures. An independent official publication can still
# contribute evidence to the same canonical tender identity.
JAMMU_RECORD_ENABLED = """(t.source_key<>'aiims-jammu' OR EXISTS (
    SELECT FROM source_observations jammu
    WHERE jammu.tender_id=t.id AND jammu.source_key IN ('gem','gem-global','cppp','cppp-epublish')
))"""


class JammuAdapter(ListingAdapter):
    quick_followups = True

    def __init__(self):
        super().__init__(SOURCE, PAGES, parse_listing, "aiims-jammu-register-v1", LISTING_SCOPE)

    def plan(self):
        return list(PAGES[:2])

    def plan_deep(self):
        return list(PAGES[2:])

    def pending_followups(self, connection, pages):
        with connection.cursor(row_factory=tuple_row) as cursor:
            seen = {url for url, in cursor.execute("""
                SELECT DISTINCT observation_key FROM source_observations
                WHERE source_key=%s AND observation_key=ANY(%s)
                  AND tender_id IS NOT NULL AND payload ? 'issuer_document_sha256'
            """, (SOURCE, [page.url for page in pages]))}
        return tuple(page for page in pages if page.url not in seen)

    def plan_verify(self, connection):
        urls = {url for url, in connection.execute("""
            SELECT DISTINCT o.listing_url FROM source_observations o
            JOIN tenders t ON t.id=o.tender_id
            WHERE o.source_key=%s AND t.review_state<>'excluded' AND o.payload ? 'listing_title'
        """, (SOURCE,))}
        return [page for page in PAGES if page.url in urls]

    def persist_verify(self, connection, result):
        if result.page not in PAGES:
            raise ValueError("The verification page is outside the supported Jammu registers.")
        members = {notice["key"]: notice for notice in result.data}
        matched = set()
        with connection.cursor(row_factory=tuple_row) as cursor:
            rows = cursor.execute("""
                SELECT DISTINCT ON (o.observation_key) o.observation_key,o.tender_id,o.payload
                FROM source_observations o JOIN tenders t ON t.id=o.tender_id
                WHERE o.source_key=%s AND o.listing_url=%s AND t.review_state<>'excluded'
                   AND o.payload ? 'listing_title'
                ORDER BY o.observation_key,o.observed_at DESC,o.id DESC
            """, (SOURCE, result.page.url)).fetchall()
            for key, owner, previous in rows:
                observed = members.get(key)
                if observed and previous.get("issuer_document_sha256") and not observed["reference"]:
                    observed = {**observed, "reference": previous["reference"],
                                "issuer_document_sha256": previous["issuer_document_sha256"]}
                status = "not_on_page" if not observed else "unchanged" if observed == previous else "changed"
                cursor.execute("""
                    INSERT INTO listing_verification_checks(tender_id,listing_url,status,previous,observed)
                    VALUES (%s,%s,%s,%s,%s)
                """, (owner, result.page.url, status, Jsonb(previous), Jsonb(observed) if observed else None))
                if status == "changed":
                    matched.update(self._persist_listing(
                        connection, replace(result, data=[observed]), result.page.url, resolved=True,
                    ).tender_ids)
        return PersistedPage(len({str(row[1]) for row in rows}), len(rows), sorted(matched))

    def accepts_page(self, page):
        return bool(page and (page in PAGES or identity_page(page.url) == page))

    def fetch(self, page):
        if page not in PAGES:
            if not self.accepts_page(page):
                raise FetchError("UNSUPPORTED_PAGE", "The attachment is outside the AIIMS Jammu identity scope.")
            from critical_app.document_extract import MAX_DOCUMENT_BYTES, extract_sections, pdf_sections

            check_robots(page.url, ORIGIN + "/robots.txt")
            blob = public_get(page.url, content_type={"application/pdf", "application/octet-stream"}, limit=MAX_DOCUMENT_BYTES)
            if not blob.startswith(b"%PDF-"):
                raise FetchError("UNEXPECTED_RESPONSE", "The AIIMS Jammu original did not return PDF bytes.")
            try:
                sections, _, layout, _ = pdf_sections(blob, allow_ocr=False)
                first_page_layout = {section: layout.get(section, []) for section, _ in sections[:1]}
                parsed = extract_sections(sections[:1], [], layout_fields=first_page_layout)
            except (RuntimeError, ValueError):
                raise FetchError("PARSE_ERROR", "The AIIMS Jammu original could not be read.") from None
            reference = parsed["fields"].get("bid_reference", {}).get("value", "").upper()
            conflict = any(note.startswith("Conflicting values for bid_reference") for note in parsed["notes"])
            if conflict or not GEM_ISSUER_REFERENCE.fullmatch(reference):
                raise FetchError("IDENTITY_UNCONFIRMED", "The linked original did not establish one labeled GeM bid reference.")
            result = {"url": page.url, "reference": reference}
            return FetchedPage([result], len(blob), sha256(blob).hexdigest(), page, scope_limit=IDENTITY_SCOPE)
        result = super().fetch(page)
        followups = tuple(dict.fromkeys(
            checkpoint for notice in result.data if candidate(notice) and not notice["reference"]
            if (checkpoint := identity_page(notice["url"]))
        ))
        return replace(result, followups=followups, reported_results=len(result.data), scope_limit=LISTING_SCOPE)

    def persist(self, connection, result):
        if not self.accepts_page(result.page):
            raise ValueError("The observation does not belong to AIIMS Jammu.")
        if result.page in PAGES:
            return self._persist_listing(connection, result, result.page.url)
        return self._persist_identity(connection, result)

    def _persist_listing(self, connection, result, listing_url, *, resolved=False):
        identities, snapshots = set(), set()
        with connection.cursor(row_factory=tuple_row) as cursor:
            for notice in result.data:
                tender_id = None
                waiting = candidate(notice) and not notice["reference"] and identity_page(notice["url"])
                if waiting:
                    saved = cursor.execute("""
                        SELECT payload->>'reference',payload->>'issuer_document_sha256'
                        FROM source_observations WHERE source_key=%s AND observation_key=%s
                            AND listing_url=%s AND tender_id IS NOT NULL
                            AND payload ? 'issuer_document_sha256'
                        ORDER BY observed_at DESC,id DESC LIMIT 1
                    """, (SOURCE, notice["key"], listing_url)).fetchone()
                    if saved:
                        notice = {**notice, "reference": saved[0], "issuer_document_sha256": saved[1]}
                        waiting = False
                if candidate(notice) and not waiting:
                    tender_id = self.record_candidate(cursor, notice, listing_url)
                    identities.add(str(tender_id))
                elif notice["kind"] == "supplemental" and notice["reference"]:
                    tender_id = self._existing_reference(cursor, notice["reference"])
                    if tender_id:
                        bind_institutional_amendments(cursor, tender_id, notice["reference"], SOURCE)
                digest = stable_hash(listing_url, json.dumps(notice, sort_keys=True))
                snapshots.add((notice["key"], digest))
                if not tender_id and not waiting and not notice["reference"] and not notice["linked_notices"]:
                    if cursor.execute("""
                        SELECT 1 FROM source_observations WHERE source_key=%s AND listing_url=%s
                          AND observation_key=%s AND payload @> %s
                    """, (SOURCE, listing_url, notice["key"], Jsonb(legacy_payload(notice)))).fetchone():
                        continue
                cursor.execute("""
                    INSERT INTO source_observations(source_key,listing_url,observation_key,payload,content_hash,tender_id,legal_change_at)
                    VALUES (%s,%s,%s,%s,%s,%s,CASE WHEN %s THEN clock_timestamp() END)
                    ON CONFLICT (source_key,observation_key,content_hash) DO UPDATE
                    SET tender_id=excluded.tender_id,reappeared_at=transaction_timestamp()
                    WHERE source_observations.tender_id IS NULL AND excluded.tender_id IS NOT NULL
                      AND source_observations.payload->>'kind'='supplemental'
                """, (SOURCE, listing_url, notice["key"], Jsonb(notice), digest, tender_id,
                       bool(tender_id and notice["kind"] == "supplemental")))
                if tender_id and notice["kind"] == "supplemental":
                    identities.add(str(tender_id))
                if tender_id and candidate(notice) and notice["reference"]:
                    bind_institutional_amendments(cursor, tender_id, notice["reference"], SOURCE)
            if not resolved:
                cursor.execute("UPDATE sources SET status='partial',detail=%s WHERE key=%s", (LISTING_SCOPE, SOURCE))
        return PersistedPage(len(identities), len(snapshots), sorted(identities))

    def _persist_identity(self, connection, result):
        proof = result.data[0]
        identities = set()
        with connection.cursor(row_factory=tuple_row) as cursor:
            listings = cursor.execute("""
                SELECT DISTINCT ON (listing_url) listing_url,payload
                FROM source_observations WHERE source_key=%s AND observation_key=%s
                    AND payload ? 'categories'
                ORDER BY listing_url,observed_at DESC,id DESC
            """, (SOURCE, result.page.url)).fetchall()
        for listing_url, notice in listings:
            if not candidate(notice) or notice["kind"] in {"supplemental", "non_competitive"}:
                continue
            resolved = {**notice, "reference": proof["reference"], "issuer_document_sha256": result.content_fingerprint}
            identities.update(self._persist_listing(
                connection, replace(result, data=[resolved]), listing_url, resolved=True,
            ).tender_ids)
        return PersistedPage(len(identities), 0, sorted(identities))

    @staticmethod
    def _existing_reference(cursor, reference):
        if GEM_ISSUER_REFERENCE.fullmatch(reference):
            _, row = find_gem_issuer_record(cursor, reference)
        elif NIC_ISSUER_REFERENCE.fullmatch(reference):
            _, row = find_nic_issuer_record(cursor, reference, SOURCE)
        else:
            row = cursor.execute("""
                SELECT id FROM tenders WHERE source_key=%s AND upper(official_id)=%s
                ORDER BY first_seen,id LIMIT 1
            """, (SOURCE, reference)).fetchone()
        return row[0] if row else None

    def record_candidate(self, cursor, notice, listing_url):
        reference = notice["reference"]
        existing = self._existing_reference(cursor, reference) if reference else None
        if existing:
            return existing
        legacy = cursor.execute("""
            SELECT id FROM tenders WHERE source_key=%s AND identity_namespace=%s AND url=%s
        """, (SOURCE, SOURCE, notice["url"])).fetchone()
        if legacy:
            if reference:
                cursor.execute("""
                    UPDATE tenders SET verified_reference=%s WHERE id=%s AND verified_reference IS NULL
                """, (reference, legacy[0]))
            return legacy[0]
        # Use the established GeM namespace so a later GeM scan shares this UUID.
        is_gem = bool(reference and GEM_ISSUER_REFERENCE.fullmatch(reference))
        document = PurePosixPath(unquote(urlsplit(notice["url"]).path)).name
        official_id = reference or document
        namespace = f"{SOURCE}:{stable_hash(notice['key'])}"
        if is_gem:
            namespace = "gem:issuer-id:" + reference
        elif reference and NIC_ISSUER_REFERENCE.fullmatch(reference):
            namespace = "nic:issuer-id:" + reference
        params = namespace, official_id, notice["listing_title"], SOURCE, notice["url"], notice["date"]
        row = cursor.execute("""
            INSERT INTO tenders(identity_namespace,official_id,title,source_key,url,published)
            VALUES (%s,%s,%s,%s,%s,%s)
            ON CONFLICT (identity_namespace,official_id) DO NOTHING RETURNING id
        """, params).fetchone()
        if not row:
            row = cursor.execute("""
                SELECT id FROM tenders WHERE identity_namespace=%s AND official_id=%s
            """, (namespace, official_id)).fetchone()
        return self._listing_items(cursor, row[0], notice, listing_url)

    @staticmethod
    def _listing_items(cursor, tender_id, notice, listing_url):
        for category in notice["categories"]:
            cursor.execute("""
                INSERT INTO tender_items(tender_id,item_key,description,category_key,classification,evidence,evidence_url)
                VALUES (%s,%s,%s,%s,'review',%s,%s)
                ON CONFLICT (tender_id,item_key) DO NOTHING
            """, (tender_id, "listing:" + category, notice["listing_title"], category,
                  "Equipment suggested by the official institutional listing. Verify the original.", listing_url))
        return tender_id


ADAPTER = JammuAdapter()
