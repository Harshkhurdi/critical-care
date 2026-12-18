"""HITES's public current tenders, targeted archive searches and linked documents."""

from datetime import datetime, timezone
from hashlib import sha256
import json
import re
from urllib.parse import quote, unquote, urlsplit
from urllib.request import HTTPSHandler, ProxyHandler, build_opener

from .hll import gem_reference
from .institutional_candidates import NON_ACQUISITION, SUPPLEMENTAL, equipment_signals
from .listings import ListingAdapter, stable_hash
from .public_http import HTML_LIMIT, TLS_CONTEXT, NoRedirect, check_robots, public_get
from .types import FetchError, FetchedPage, PageSpec

SOURCE = "hites"
PUBLIC_HOST = "hllhites.com"
API_HOST = "api.hllhites.com"
CURRENT_URL = f"https://{PUBLIC_HOST}/tenders/tender"
ARCHIVE_URL = f"https://{PUBLIC_HOST}/tenders/archieveTender"
LISTING_URLS = (CURRENT_URL, ARCHIVE_URL)
API_ORIGIN = f"https://{API_HOST}"
API = API_ORIGIN + "/hites/service/website"
ROBOTS = API_ORIGIN + "/robots.txt"
TENDER_ID = re.compile(r"(?:T_ID_[0-9]{13}[A-Za-z0-9_-]{8,40}|[1-9][0-9]{0,11}|TA[0-9]{3,8})")
CONTENT_ID = re.compile(r"TF_ID_[0-9]{13}[A-Za-z0-9_-]{8,40}")
DOCUMENT_PATH = re.compile(
    rf"/data/HITES/20[0-9]{{2}}/[A-Za-z]+/ContentDocs/{CONTENT_ID.pattern}/[^/\\?#%]{{1,240}}\.(pdf|xlsx?|csv)",
    re.I,
)
LEGACY_PDF_PATH = re.compile(r"/data/HITES/tenders/_[0-9]{1,20}\.(pdf)", re.I)
PRIMARY_PDF_LABEL = re.compile(r"^(?:bid document|bidding document|tender(?: document)?)\b|^TED$", re.I)
AMENDMENT = re.compile(r"\b(?:amendments?|clarifications?|pre[ -]?bid)\b", re.I)
MEDICAL_PACKAGE = re.compile(r"\bM\s*&\s*E items\b|\b(?:critical care|CCHB)\b.{0,35}\bequipment\b", re.I)
ACCESSORY = re.compile(
    r"\b(?:ventilator (?:circuits?|tubing|filters?)|defibrillator (?:pads?|batteries)|"
    r"(?:syringe|infusion) pump (?:sets?|tubing)|c[ -]arm (?:covers?|compatibility))\b", re.I,
)
ARCHIVE_SEARCHES = (
    ("jhajjar", "Jhajjar"), ("bathinda", "Bathinda"), ("mohali", "Mohali"), ("sas-nagar", "SAS Nagar"),
    ("mullanpur", "Mullanpur"), ("new-chandigarh", "New Chandigarh"), ("sangrur", "Sangrur"),
    ("patiala", "Patiala"), ("amritsar", "Amritsar"), ("ludhiana", "Ludhiana"), ("faridkot", "Faridkot"),
    ("nangal", "Nangal"), ("punjab", "Punjab"), ("chandigarh", "Chandigarh"), ("haryana", "Haryana"),
    ("jammu", "Jammu"), ("kashmir", "Kashmir"), ("himachal", "Himachal"), ("bilaspur", "Bilaspur"),
    ("uttarakhand", "Uttarakhand"), ("rishikesh", "Rishikesh"),
)
CURRENT = PageSpec("current", 1, CURRENT_URL)
ARCHIVE_PAGES = {
    PageSpec(f"archive:{key}", number, ARCHIVE_URL): term
    for number, (key, term) in enumerate(ARCHIVE_SEARCHES, 2)
}
PAGES_BY_NUMBER = {page.number: page for page in (CURRENT, *ARCHIVE_PAGES)}
PAGE_SIZE = 20
SCOPE = (
    "HITES current register and scoped archived title/reference searches. The public response supplies all displayed "
    "client-paginated rows. Buyer documents, contractual delivery and independent amendments are checked separately."
)


def document_route(value):
    """Allow exact first-party document locations exposed by the HITES document service."""
    if not isinstance(value, str) or not value.isprintable():
        return None
    try:
        url = urlsplit(value)
    except ValueError:
        return None
    path = unquote(url.path)
    match = DOCUMENT_PATH.fullmatch(path) or LEGACY_PDF_PATH.fullmatch(path)
    if ((url.scheme, url.netloc) != ("https", API_HOST) or url.query or url.fragment
            or not match or not path.isprintable() or "\ufffd" in path):
        return None
    return API_ORIGIN + quote(path, safe="/"), path.rsplit(".", 1)[1].lower()


def fetch_rows(path, headers, referer):
    url = API + path
    check_robots(url, ROBOTS)
    opener = build_opener(ProxyHandler({}), HTTPSHandler(context=TLS_CONTEXT), NoRedirect())
    opener.addheaders = list(headers.items())
    body = public_get(url, content_type={"application/json", "text/plain"}, limit=HTML_LIMIT, opener=opener,
                      referer=referer)
    try:
        reply = json.loads(body)
    except (ValueError, RecursionError):
        raise FetchError("PARSE_ERROR", "HITES returned an unreadable public result.") from None
    if (not isinstance(reply, dict) or reply.get("status") is not True or not isinstance(reply.get("object"), list)
            or any(not isinstance(row, dict) for row in reply["object"])):
        raise FetchError("PARSE_ERROR", "HITES returned an unverified public result.")
    return reply["object"], body


def listed_day(value):
    # The public register displays a calendar date. These timestamps do not establish a submission clock.
    if type(value) is int and 946_684_800_000 <= value <= 4_102_444_800_000:
        return datetime.fromtimestamp(value / 1000, timezone.utc).date().isoformat()
    return None


def parse_notices(rows, page, term):
    used = set()
    notices = []
    for row in rows:
        tender_id, title, reference = (row.get(field) for field in ("id", "name", "tenderNo"))
        if (row.get("type") != "Tender" or not isinstance(tender_id, str) or not TENDER_ID.fullmatch(tender_id)
                or tender_id in used or not isinstance(title, str) or not title.strip() or not isinstance(reference, str)):
            raise FetchError("PARSE_ERROR", "A HITES row has an unverified tender identity.")
        used.add(tender_id)
        if term and term.casefold() not in f"{title}\n{reference}".casefold():
            # This is the same visible title/reference filter used by the public page.
            continue
        title, reference = (" ".join(value.split()) for value in (title, reference))
        supplemental = bool(SUPPLEMENTAL.search(title) or AMENDMENT.search(title))
        acquisition = not supplemental and not NON_ACQUISITION.search(title)
        signals = equipment_signals(ACCESSORY.sub("", title), acquisition)
        if acquisition and not signals["categories"] and MEDICAL_PACKAGE.search(title):
            signals["potential_medical"] = True
        division = row.get("masterDivisionDTO")
        exact_reference = gem_reference(reference) or (reference if "/" in reference and re.search(r"\d", reference) else None)
        notices.append({
            "key": stable_hash(SOURCE, tender_id), "kind": "supplemental" if supplemental else "tender",
            "reference": exact_reference if not supplemental else None,
            "institution_reference": reference, "listing_notice_id": tender_id, "listing_title": title,
            "listing_division": division.get("name") if isinstance(division, dict) else None,
            "listing_section": "archive" if term else "current", "notice_url": page.url, "url": page.url,
            "listed_publication_text": listed_day(row.get("tenderDate")),
            "listed_end_date": listed_day(row.get("closingDate")), "listed_amendment_date": listed_day(row.get("corrigendumDate")),
            "linked_notices": [], "unreviewed_related_count": int(bool(row.get("corrigendumFileUrl"))),
            **signals,
        })
    return notices


def add_documents(notice, rows):
    documents = []
    for row in rows:
        parent, path, label = (row.get(field) for field in ("tenderDTO", "fileUrl", "fileName"))
        if (not isinstance(parent, dict) or parent.get("id") != notice["listing_notice_id"]
                or not isinstance(parent.get("tenderNo"), str)
                or " ".join(parent["tenderNo"].split()) != notice["institution_reference"]):
            raise FetchError("PARSE_ERROR", "HITES returned a document for a different tender.")
        if not isinstance(path, str) or not isinstance(label, str):
            raise FetchError("PARSE_ERROR", "HITES returned an unverified document row.")
        route = document_route(API_ORIGIN + "/" + path.lstrip("/"))
        if route:
            url, suffix = route
            documents.append((" ".join(label.split()), url, suffix))
        else:
            notice["unreviewed_related_count"] += 1
    documents = list(dict.fromkeys(documents))
    primary = [url for label, url, suffix in documents if suffix == "pdf" and PRIMARY_PDF_LABEL.search(label)
               and not (AMENDMENT.search(label) or SUPPLEMENTAL.search(label))]
    if len(set(primary)) == 1:
        notice["url"] = primary[0]
    notice["linked_notices"] = [{"label": label, "url": url} for label, url, _ in documents if url != notice["url"]]


def observation_without_primary(notice, stage):
    # A listing or supplemental links can remain visible without creating a tender whose URL is HTML.
    return {**notice, "key": stable_hash(SOURCE, stage, notice["listing_notice_id"]),
            "listing_candidate_categories": notice["categories"],
            "listing_potential_medical": bool(notice.get("potential_medical")),
            "categories": [], "potential_medical": False}


def listing_page(base, ordinal, fingerprint):
    return PageSpec(f"{base.key}:page:{ordinal}:{fingerprint}", ordinal * 100 + base.number, base.url)


def listing_position(page):
    if page in PAGES_BY_NUMBER.values():
        return page, 1, None
    if page and (match := re.fullmatch(r"(?:current|archive:[a-z0-9-]+):page:([1-9][0-9]{0,3}):([a-f0-9]{64})", page.key)):
        base, ordinal = PAGES_BY_NUMBER.get(page.number % 100), int(match[1])
        if base and ordinal > 1 and page == listing_page(base, ordinal, match[2]):
            return base, ordinal, match[2]
    return None


def document_page(base, position, tender_id, identity):
    key = f"documents:{base.number}:{position}:{tender_id}:{identity}"
    return PageSpec(key, 1_000_000 + position * 100 + base.number, base.url)


def document_position(page):
    if page and (match := re.fullmatch(rf"documents:([1-9][0-9]?):([1-9][0-9]{{0,5}}):({TENDER_ID.pattern}):([a-f0-9]{{64}})", page.key)):
        base, position, tender_id, identity = PAGES_BY_NUMBER.get(int(match[1])), int(match[2]), match[3], match[4]
        if base and page == document_page(base, position, tender_id, identity):
            return base, tender_id, identity
    return None


class HITESAdapter(ListingAdapter):
    quick_followups = True
    reconcile_followups = True

    def __init__(self):
        super().__init__(SOURCE, (CURRENT, *ARCHIVE_PAGES), None, "hites-public-tenders-v1", SCOPE)

    def plan(self):
        return [CURRENT]

    def plan_deep(self):
        return [CURRENT, *ARCHIVE_PAGES]

    def accepts_page(self, page):
        return listing_position(page) is not None or document_position(page) is not None

    def reconciliation_base(self, page):
        """Resolve a saved fingerprint or document checkpoint to its reviewed base search."""
        position = listing_position(page) or document_position(page)
        return position[0] if position and position[0] != page else None

    def record_candidate(self, cursor, notice, listing_url):
        tender_id = super().record_candidate(cursor, notice, listing_url)
        route = document_route(notice["url"])
        if route and route[1] == "pdf":
            cursor.execute("""
                UPDATE tenders SET url=%s WHERE id=%s AND source_key=%s AND url IN (%s,%s)
            """, (route[0], tender_id, self.source, CURRENT_URL, ARCHIVE_URL))
        return tender_id

    def persist(self, connection, result):
        from . import hites_archive

        if isinstance(result, hites_archive.ArchivePage):
            try:
                hites_archive.persist_archive_originals(
                    connection, result.review, stable_hash(SOURCE, hites_archive.PARENT_ID),
                )
            except OSError as error:
                raise FetchError("LOCAL_STORAGE_ERROR", "The archive originals could not be saved locally.") from error
        return super().persist(connection, result)

    def fetch(self, page):
        if position := listing_position(page):
            return self.fetch_listing(page, *position)
        if position := document_position(page):
            return self.fetch_documents(page, *position)
        raise FetchError("UNSUPPORTED_PAGE", "The requested page is outside the reviewed HITES searches.")

    def fetch_listing(self, page, base, ordinal, expected):
        term = ARCHIVE_PAGES.get(base, "")
        headers = {"type": "Tender", "isArchive": "1" if term else "0", "currentPage": "1", "search": term}
        if term:
            headers["sortOrder"] = "Desc"
        rows, body = fetch_rows("/tender", headers, page.url)
        notices = parse_notices(rows, page, term)
        fingerprint = stable_hash(*(notice["listing_notice_id"] for notice in notices))
        start = (ordinal - 1) * PAGE_SIZE
        end = start + PAGE_SIZE
        if expected is not None and (expected != fingerprint or start >= len(notices)):
            raise FetchError("RESULT_SET_CHANGED", "HITES changed this result set before its next displayed page.")
        followups = [listing_page(base, ordinal + 1, fingerprint)] if end < len(notices) else []
        for position, notice in enumerate(notices[start:end], start + 1):
            if notice["categories"] or notice.get("potential_medical"):
                identity = stable_hash(notice["institution_reference"], notice["listing_title"])
                followups.append(document_page(base, position, notice["listing_notice_id"], identity))
        observations = [observation_without_primary(notice, "listing") for notice in notices[start:end]]
        return FetchedPage(observations, len(body), sha256(body).hexdigest(), page, tuple(followups), len(notices), SCOPE)

    def fetch_documents(self, page, base, tender_id, expected_identity):
        from . import hites_archive

        rows, body = fetch_rows("/tenderFile", {"tenderId": tender_id}, page.url)
        scope = "Documents from the matched HITES notice's public download control."
        if not rows:
            return FetchedPage([], len(body), sha256(body).hexdigest(), page, scope_limit=scope)
        parent = rows[0].get("tenderDTO")
        if not isinstance(parent, dict) or parent.get("id") != tender_id:
            raise FetchError("PARSE_ERROR", "HITES returned documents for a different tender.")
        notices = parse_notices([parent], page, ARCHIVE_PAGES.get(base, ""))
        if not notices or stable_hash(notices[0]["institution_reference"], notices[0]["listing_title"]) != expected_identity:
            raise FetchError("RESULT_SET_CHANGED", "HITES changed the matched tender before its document lookup.")
        notice = notices[0]
        add_documents(notice, rows)
        if tender_id == hites_archive.PARENT_ID and base.key == "archive:jhajjar":
            review = hites_archive.inspect_archive(rows, page.url)
            parent = observation_without_primary(notice, "linked-notices")
            observations = hites_archive.archive_observations(review, parent)
            network_files = {(original.url, original.digest): len(original.body)
                             for original in review.originals}
            # ZIP members share the archive's source URL and are extracted locally.
            local_members = {(item["url"], item["sha256"]) for document in review.documents
                             for item in document.get("members", ())}
            local_members.update((lot["original"]["url"], lot["original"]["sha256"]) for lot in review.lots)
            byte_length = len(body) + sum(size for key, size in network_files.items() if key not in local_members)
            return hites_archive.ArchivePage(
                observations, byte_length, hites_archive.archive_fingerprint(body, review), page,
                reported_results=len(review.lots),
                scope_limit="Reviewed historical HITES archive group 1061 and its sixteen individual GeM bids.",
                review=review,
            )
        if document_route(notice["url"]) is None:
            notice = observation_without_primary(notice, "linked-notices")
        return FetchedPage([notice], len(body), sha256(body).hexdigest(), page, scope_limit=scope)


ADAPTER = HITESAdapter()
