"""AIIMS Bilaspur's public GeM, CPPP, and quotation listings."""

from datetime import datetime
from hashlib import sha256
import json
import re
from urllib.parse import urljoin, urlsplit

from .institutional_candidates import is_medical_package
from .listings import ListingAdapter, excluded_institution, matches_for, stable_hash
from .public_http import HTML_LIMIT, check_robots, has_captcha, public_get
from .tables import PublicTable, table_rows
from psycopg.rows import tuple_row
from psycopg.types.json import Jsonb

from .types import FetchedPage, FetchError, PageSpec, PersistedPage

BASE = "https://aiimsbilaspur.edu.in"
GEM = f"{BASE}/index.php/procurement/tender/gem"
CPPP = f"{BASE}/procurement/tender/cppp"
NIQ = f"{BASE}/procurement/niq"
OTHER_NOTICES = f"{BASE}/procurement/notice/others"
OBJECTIONS = f"{BASE}/procurement/notice-for-proprietary-items/objection-calling"
ARCHIVE = f"{BASE}/procurement/archive"
HEADERS = (
    "S.No.", "Reference No.", "Title", "Pre Bid Date", "Start Date", "End Date",
    "Extend Date", "Related Document", "Remarks",
)
BID_NUMBER = re.compile(r"\bGEM/\d{4}/B/\d+\b", re.IGNORECASE)
ARCHIVE_HEADERS = ("Sr. No.", "Reference No.", "Title", "Start Date", "End Date", "Related Document", "Category", "Remarks")
ARCHIVE_PAGE_SIZE = 500
FOLLOW_UP = re.compile(
    r"\b(?:corrigendum|cancellation|withdrawal|extension|addendum|amendment|award|evaluation|objections?)\b", re.I,
)


def civil_date(value: str) -> str | None:
    try:
        return datetime.strptime(value, "%d-%m-%Y").date().isoformat()
    except ValueError:
        return None


def official_documents(page_url: str, links: list[str]) -> list[str]:
    documents = []
    for href in links:
        try:
            parsed = urlsplit(urljoin(page_url, href))
        except ValueError:
            continue
        if (
            parsed.scheme == "https"
            and parsed.netloc in {"aiimsbilaspur.edu.in", "www.aiimsbilaspur.edu.in"}
            and parsed.path.startswith("/sites/default/files/")
        ):
            documents.append(parsed.geturl())
    return list(dict.fromkeys(documents))


def parse_bilaspur(html: str, page: PageSpec) -> list[dict]:
    rows = table_rows(html, "procurementTable")
    if not rows or tuple(cell.text for cell in rows[0]) != HEADERS:
        raise ValueError("The Bilaspur listing headers changed.")
    if len(rows) == 1:
        raise ValueError("No notice rows were found in the Bilaspur listing.")
    notices = []
    for row in rows[1:]:
        if len(row) != len(HEADERS) or not row[0].text.isascii() or not row[0].text.isdecimal():
            raise ValueError("A Bilaspur listing row has an unexpected layout.")
        reference, title = row[1].text, row[2].text
        if not title:
            raise ValueError("A Bilaspur listing row is missing its title.")
        if excluded_institution(f"{reference} {title}"):
            continue
        documents = official_documents(page.url, row[7].links)
        bid = BID_NUMBER.search(f"{reference} {title}")
        if bid:
            bid_number = bid.group().upper()
            key = stable_hash("gem-bid", bid_number)
        else:
            bid_number = None
            key = stable_hash("notice", reference, title, documents[0] if not reference and documents else "")
        categories = matches_for(title)
        notice = {
            "key": key,
            "reference": bid_number or reference or None,
            "institution_reference": reference or None,
            "url": documents[0] if documents else page.url,
            "linked_notices": [{"label": "Related document", "url": document} for document in documents[1:]],
            "categories": categories,
            "listed_pre_bid_date": civil_date(row[3].text),
            "listed_start_date": civil_date(row[4].text),
            "listed_end_date": civil_date(row[5].text),
            "listed_extension_date": civil_date(row[6].text),
        }
        if not categories and documents and is_medical_package(title):
            notice["potential_medical"] = True
        if page.url in {OTHER_NOTICES, OBJECTIONS}:
            notice["kind"] = "supplemental"
            notice["listing_title"] = title
            if page.url == OBJECTIONS:
                notice["notice_type"] = "proprietary_objection"
            notice["categories"] = []
            notice.pop("potential_medical", None)
        notices.append(notice)
    return notices


def archive_page(ordinal: int) -> PageSpec:
    # Drupal's query is zero-based while the publisher's page label is one-based.
    url = ARCHIVE if ordinal == 1 else f"{ARCHIVE}?page={ordinal - 1}"
    return PageSpec(f"archive:{ordinal}", ordinal + 7, url)


class ArchiveTable(PublicTable):
    def __init__(self):
        super().__init__("archiveTable")
        self.in_pager = False
        self.pager_text: list[str] = []
        self.next_links: list[str] = []

    def handle_starttag(self, tag, attrs):
        super().handle_starttag(tag, attrs)
        attributes = dict(attrs)
        if tag == "nav" and attributes.get("aria-labelledby") == "pagination-heading":
            self.in_pager = True
        if self.in_pager and tag == "a" and attributes.get("rel") == "next" and attributes.get("href"):
            self.next_links.append(attributes["href"])

    def handle_data(self, data):
        super().handle_data(data)
        if self.in_pager:
            self.pager_text.append(data)

    def handle_endtag(self, tag):
        super().handle_endtag(tag)
        if tag == "nav":
            self.in_pager = False


def read_archive(html: str, page: PageSpec) -> tuple[list[dict], tuple[PageSpec, ...]]:
    table = ArchiveTable()
    table.feed(html)
    table.close()
    ordinal = page.number - 7
    if (
        not table.closed or len(table.rows) < 2 or len(table.rows) > ARCHIVE_PAGE_SIZE + 1
        or tuple(cell.text for cell in table.rows[0]) != ARCHIVE_HEADERS
        or (table.pager_text and not re.search(rf"\bPage\s+{ordinal}\b", " ".join(table.pager_text)))
        or (not table.pager_text and ordinal > 1)
    ):
        raise ValueError("The Bilaspur archive did not match its published page.")
    followups = ()
    if table.next_links:
        next_page = archive_page(ordinal + 1)
        if table.next_links != [next_page.url.removeprefix(BASE)] or len(table.rows) != ARCHIVE_PAGE_SIZE + 1:
            raise ValueError("The Bilaspur archive published an unexpected next page.")
        followups = (next_page,)
    notices = []
    for index, row in enumerate(table.rows[1:], (ordinal - 1) * ARCHIVE_PAGE_SIZE + 1):
        if len(row) != len(ARCHIVE_HEADERS) or row[0].text != str(index) or not row[2].text:
            raise ValueError("A Bilaspur archive row has an unexpected layout.")
        reference = row[1].text if row[1].text != "-" else ""
        title, category = row[2].text, row[6].text
        if excluded_institution(f"{reference} {title}"):
            continue
        documents = official_documents(page.url, row[5].links)
        bid = BID_NUMBER.search(f"{reference} {title}")
        primary = documents[0] if documents else page.url
        supplemental = category == "Objection Calling" or bool(FOLLOW_UP.search(title))
        notices.append({
            "key": stable_hash("bilaspur-archive", reference, title, primary),
            "kind": "supplemental" if supplemental else "archive",
            "reference": bid.group().upper() if bid else reference or None,
            "institution_reference": reference or None,
            "listing_title": title,
            "listed_category": category,
            "archive_start_date": civil_date(row[3].text),
            "archive_end_date": civil_date(row[4].text),
            "categories": [],
            "listed_categories": matches_for(title) if not supplemental else [],
            "url": primary,
            "linked_notices": [{"label": "Related document", "url": document} for document in documents[1:]],
        })
    return notices, followups


class BilaspurAdapter(ListingAdapter):
    def __init__(self):
        super().__init__(
            "aiims-bilaspur",
            (
                PageSpec("gem-page-1", 1, GEM), PageSpec("cppp-page-1", 2, CPPP),
                PageSpec("niq-page-1", 3, NIQ), PageSpec("gem-page-2", 4, f"{GEM}?page=1"),
                PageSpec("niq-page-2", 5, f"{NIQ}?page=1"),
                PageSpec("other-notices", 6, OTHER_NOTICES),
                PageSpec("objections", 7, OBJECTIONS),
                archive_page(1),
            ),
            parse_bilaspur,
            "bilaspur-procurement-v2",
            "Institution GeM, CPPP and NIQ listings. Comprehensive adds proprietary objections, other notices and the official archive.",
        )

    def plan(self) -> list[PageSpec]:
        return list(self.pages[:3])

    def plan_deep(self) -> list[PageSpec]:
        return list(self.pages[:5])

    def plan_comprehensive(self) -> list[PageSpec]:
        return list(self.pages)

    def accepts_page(self, page: PageSpec | None) -> bool:
        if super().accepts_page(page):
            return True
        key = re.fullmatch(r"archive:([1-9][0-9]{0,7})", page.key) if page else None
        return bool(key and page == archive_page(int(key[1])))

    def fetch(self, page: PageSpec) -> FetchedPage:
        if not page.key.startswith("archive:"):
            return super().fetch(page)
        if not self.accepts_page(page):
            raise FetchError("UNSUPPORTED_PAGE", "The requested page is outside the reviewed Bilaspur archive.")
        check_robots(page.url, f"{BASE}/robots.txt")
        body = public_get(page.url, content_type="text/html", limit=HTML_LIMIT)
        try:
            notices, followups = read_archive(body.decode("utf-8-sig"), page)
        except ValueError:
            if has_captcha(body.decode("utf-8", errors="replace")):
                raise FetchError("CAPTCHA_REQUIRED", "AIIMS Bilaspur requested a CAPTCHA for the archive.") from None
            raise FetchError("PARSE_ERROR", "The AIIMS Bilaspur archive did not match its published format.") from None
        scope = "Historical publisher records. Published archive dates do not establish a current submission window."
        return FetchedPage(notices, len(body), sha256(body).hexdigest(), page, followups, scope_limit=scope)

    def plan_verify(self, connection) -> list[PageSpec]:
        # The only work is revisiting known public pages where saved candidates appeared.
        with connection.cursor(row_factory=tuple_row) as cursor:
            urls = {url for url, in cursor.execute("""
                SELECT DISTINCT o.listing_url FROM source_observations o
                JOIN tenders t ON t.id=o.tender_id
                WHERE o.source_key=%s AND t.review_state <> 'excluded'
            """, (self.source,))}
        return [page for page in self.pages if page.url in urls]

    def persist_verify(self, connection, result) -> PersistedPage:
        if result.page not in self.pages:
            raise ValueError("The verification result is outside the supported listing.")
        current = {notice["key"]: notice for notice in result.data}
        tender_ids = set()
        events = 0
        with connection.cursor(row_factory=tuple_row) as cursor:
            prior = cursor.execute("""
                SELECT DISTINCT ON (o.observation_key) o.observation_key,o.tender_id,
                    coalesce(checked.observed,o.payload)
                FROM source_observations o JOIN tenders t ON t.id=o.tender_id
                LEFT JOIN LATERAL (
                    SELECT v.observed FROM listing_verification_checks v
                    WHERE v.tender_id=o.tender_id AND v.listing_url=o.listing_url
                        AND v.observed ->> 'key'=o.observation_key AND v.checked_at > o.observed_at
                    ORDER BY v.id DESC LIMIT 1
                ) checked ON true
                WHERE o.source_key=%s AND o.listing_url=%s AND t.review_state <> 'excluded'
                ORDER BY o.observation_key,o.observed_at DESC,o.id DESC
            """, (self.source, result.page.url)).fetchall()
            for key, tender_id, previous in prior:
                observed = current.get(key)
                status = "not_on_page" if observed is None else "unchanged" if observed == previous else "changed"
                cursor.execute("""
                    INSERT INTO listing_verification_checks(tender_id, listing_url, status,previous,observed)
                    VALUES (%s,%s,%s,%s,%s)
                """, (tender_id, result.page.url, status, Jsonb(previous), Jsonb(observed) if observed else None))
                if status == "changed":
                    digest = stable_hash(result.page.url, json.dumps(observed, sort_keys=True))
                    cursor.execute("""
                        INSERT INTO source_observations
                            (source_key,listing_url,observation_key,payload,content_hash,tender_id)
                        VALUES (%s,%s,%s,%s,%s,%s)
                        ON CONFLICT (source_key,observation_key,content_hash) DO NOTHING
                    """, (self.source, result.page.url, key, Jsonb(observed), digest, tender_id))
                events += 1
                tender_ids.add(str(tender_id))
        return PersistedPage(len(tender_ids), events, sorted(tender_ids))
