"""Discover factual notices in SKIMS Soura's materials-management registers."""

from dataclasses import replace
from hashlib import sha256
from html.parser import HTMLParser
import re
from urllib.parse import quote, unquote, urljoin, urlsplit

from .institutional import InstitutionalListingAdapter
from .institutional_candidates import ACQUISITION, NON_ACQUISITION, SUPPLEMENTAL, equipment_signals
from .listings import excluded_institution, matches_for, stable_hash
from .public_http import HTML_LIMIT, check_robots, has_captcha, public_get
from .tables import PublicTable
from .types import FetchedPage, FetchError, PageSpec

SOURCE = "skims"
ORIGIN = "https://skims.ac.in"
TENDERS = ORIGIN + "/index.php/tenders/"
ROBOTS = ORIGIN + "/robots.txt"
IMPORTS_URL = ORIGIN + "/index.php?Itemid=59&id=51%3Achief-of-materials&option=com_content&view=category"
REGISTERS = (
    ("imports", "51-materials-management-imports", "51-chief-of-materials", IMPORTS_URL),
    ("purchase-i", "52-materials-management-purchase-i", "52-materials-management-purchase-i", None),
    ("purchase-ii", "56-materials-management-purchase-ii", "56-materials-management-purchase-ii", None),
)
QUICK_PAGES = tuple(
    PageSpec(f"{register}:1", index, first or f"{TENDERS}{category}.html")
    for index, (register, category, _, first) in enumerate(REGISTERS, 1)
)
DEEP_PAGE_COUNT = 4
REGISTER_PAGE_SIZE = 20
INLINE_ARTICLES = 3
MAX_REGISTER_ORDINAL = 99_999_999
# Existing listing checkpoint numbers are shared across the three registers.
# Allocate article checkpoint numbers beyond that namespace in the same SQL int.
ARTICLE_PAGE_BASE = MAX_REGISTER_ORDINAL * len(REGISTERS)
MAX_CHECKPOINT_NUMBER = 2_147_483_647
REGISTER_KEY = r"(imports|purchase-i|purchase-ii):([1-9][0-9]{0,7})"
ARCHIVE_KEY = re.compile(REGISTER_KEY)
ARTICLE_KEY = re.compile(rf"article:{REGISTER_KEY}:([1-9]|1[0-9]|20):([1-9][0-9]{{0,9}}):([a-f0-9]{{64}})")


def archive_page(register: str, ordinal: int) -> PageSpec:
    for index, (key, _, archive, _) in enumerate(REGISTERS, 1):
        if key == register:
            return PageSpec(
                f"{register}:{ordinal}", (ordinal - 1) * len(REGISTERS) + index,
                f"{TENDERS}{archive}.html?start={(ordinal - 1) * REGISTER_PAGE_SIZE}",
            )
    raise ValueError("Unknown SKIMS procurement register.")


ARCHIVE_PAGES = tuple(
    archive_page(register, ordinal)
    for ordinal in range(2, DEEP_PAGE_COUNT + 1)
    for register, _, _, _ in REGISTERS
)
PAGES = QUICK_PAGES + ARCHIVE_PAGES
OTHER_SUPPLEMENTAL = re.compile(
    r"^(?:(?:notice(?:\s+(?:regarding|for|of)|\s*:)\s*)?opening\b|pre[ -]bid\b|clarification\b)"
    r"|\b(?:amendment|clarifications|technical evaluation|financial evaluation|date extension)\b",
    re.I,
)
ACCESSORY = re.compile(r"\b(?:consumables?|accessories|spares?|spare parts|kits?|probes?|cables?|circuits?)\b", re.I)
ORIGINAL_BID = re.compile(r"\b(?:GeM bid|bid invitation|notice inviting bids)\b", re.I)
GEM_ID = re.compile(r"\bGeM/(20\d{2})/B/(\d{4,18})\b|\bGeM/B/(20\d{2})/(\d{4,18})\b", re.I)
NIC_ID = re.compile(r"\b20\d{2}_SKIMS_\d{3,12}_\d{1,4}\b", re.I)
ARTICLE_ID = re.compile(r"(?P<id>[1-9]\d{0,9})-[a-zA-Z0-9_-]{1,350}\.html")


class RegisterTable(PublicTable):
    def __init__(self):
        super().__init__("skims-register")
        self.in_form = False

    def handle_starttag(self, tag, attrs):
        if tag == "form" and dict(attrs).get("name") == "adminForm":
            self.in_form = True
        elif tag == "table" and self.in_form and not self.depth:
            attrs = [*attrs, ("id", self.table_id)]
        super().handle_starttag(tag, attrs)

    def handle_endtag(self, tag):
        super().handle_endtag(tag)
        if tag == "form":
            self.in_form = False


class ArticleDocuments(HTMLParser):
    def __init__(self):
        super().__init__()
        self.title = None
        self.documents: list[str] = []

    def handle_starttag(self, tag, attrs):
        attrs = dict(attrs)
        if tag == "meta" and attrs.get("name") == "title":
            if self.title is not None:
                raise ValueError("The SKIMS article returned multiple titles.")
            self.title = " ".join((attrs.get("content") or "").split())
        if tag == "a" and "edocs_link" in (attrs.get("class") or "").split():
            if href := attrs.get("href"):
                self.documents.append(href)


def published_references(title: str) -> list[str]:
    references = [f"GEM/{year or reversed_year}/B/{number or reversed_number}"
                  for year, number, reversed_year, reversed_number in GEM_ID.findall(title)]
    references.extend(match.upper() for match in NIC_ID.findall(title))
    return list(dict.fromkeys(references))


def article_url(href: str, category: str) -> tuple[str, str] | None:
    if href.startswith(category + "/"):
        href = "index.php/tenders/" + href
    try:
        parts = urlsplit(urljoin(ORIGIN + "/", href))
    except ValueError:
        return None
    if parts.scheme != "https" or parts.netloc != "skims.ac.in" or parts.query or parts.fragment:
        return None
    prefix = f"/index.php/tenders/{category}/"
    if not parts.path.startswith(prefix) or not (match := ARTICLE_ID.fullmatch(parts.path[len(prefix):])):
        return None
    return match["id"], ORIGIN + parts.path


def document_url(href: str) -> str | None:
    try:
        parts = urlsplit(urljoin(ORIGIN + "/", href))
    except ValueError:
        return None
    path = unquote(parts.path)
    if parts.scheme != "https" or parts.netloc != "skims.ac.in" or parts.query or parts.fragment:
        return None
    if not re.fullmatch(r"/images/Tenders_Purchase/(?:20\d{2}/)?[^/\\?#%\x00-\x1f]{1,240}\.pdf", path, re.I):
        return None
    return ORIGIN + quote(path, safe="/")


def listing_notice(notice_id: str, url: str, title: str) -> dict | None:
    if excluded_institution(title):
        return None
    supplemental = bool(SUPPLEMENTAL.search(title) or OTHER_SUPPLEMENTAL.search(title))
    can_discover = not (supplemental or NON_ACQUISITION.search(title) or ACCESSORY.search(title))
    references = published_references(title)
    signals = equipment_signals(title, can_discover and bool(ACQUISITION.search(title) or ORIGINAL_BID.search(title)))
    return {
        "key": stable_hash(SOURCE, notice_id), "kind": "supplemental" if supplemental else "tender",
        "reference": references[0] if len(references) == 1 else None, "listed_references": references,
        "listing_notice_id": notice_id, "listing_title": title, "notice_url": url, "url": url,
        **signals,
    }


def needs_article(notice: dict) -> bool:
    return bool(
        notice["categories"] or notice.get("potential_medical")
        or (notice["kind"] == "supplemental" and notice["reference"] and matches_for(notice["listing_title"]))
    )


def article_number(listing_number: int, slot: int) -> int:
    return ARTICLE_PAGE_BASE + (listing_number - 1) * REGISTER_PAGE_SIZE + slot


def article_page(parent: PageSpec, slot: int, notice: dict) -> PageSpec:
    number = article_number(parent.number, slot)
    if number > MAX_CHECKPOINT_NUMBER:
        raise FetchError("UNSUPPORTED_PAGE", "The SKIMS article checkpoint number exceeds the supported database range.")
    digest = stable_hash(notice["listing_title"])
    return PageSpec(
        f"article:{parent.key}:{slot}:{notice['listing_notice_id']}:{digest}",
        number, notice["notice_url"],
    )


def read_listing(html: str, page: PageSpec) -> tuple[list[dict], int, tuple[PageSpec, ...]]:
    ordinal = int(page.key.rsplit(":", 1)[1])
    register_key = page.key.split(":", 1)[0]
    category = next(category for register, category, _, _ in REGISTERS if register == register_key)
    parser = RegisterTable()
    parser.feed(html)
    parser.close()
    rows = parser.rows
    if (
        not parser.closed or len(rows) < 5 or tuple(cell.text for cell in rows[1]) != ("#", "Article Title", "Hits")
        or not rows[-1] or not (pager := re.fullmatch(rf"Page {ordinal} of ([1-9]\d{{0,7}})", rows[-1][0].text))
    ):
        raise ValueError("SKIMS returned an unexpected category register or archive page.")
    notices = []
    seen = set()
    item_rows = rows[2:-3]
    final_page = int(pager[1])
    if (
        ordinal > final_page or not 1 <= len(item_rows) <= REGISTER_PAGE_SIZE
        or (ordinal < final_page and len(item_rows) != REGISTER_PAGE_SIZE)
    ):
        raise ValueError("The SKIMS row count disagrees with its published pagination.")
    followups = ()
    if DEEP_PAGE_COUNT <= ordinal < final_page:
        next_page = archive_page(register_key, ordinal + 1)
        try:
            published_urls = {urljoin(page.url, link) for cell in rows[-2] for link in cell.links}
        except ValueError:
            raise ValueError("SKIMS returned an invalid archive link.") from None
        if next_page.url not in published_urls:
            raise ValueError("SKIMS did not publish the expected next archive page.")
        followups = (next_page,)
    for position, row in enumerate(item_rows, start=(ordinal - 1) * REGISTER_PAGE_SIZE + 1):
        if len(row) != 3 or row[0].text != str(position) or not row[1].text or len(row[1].links) != 1:
            raise ValueError("A SKIMS category register row changed.")
        title = row[1].text
        article = article_url(row[1].links[0], category)
        if article is None or article[0] in seen:
            raise ValueError("A SKIMS category register returned an invalid or duplicate publication.")
        notice_id, url = article
        seen.add(notice_id)
        if notice := listing_notice(notice_id, url, title):
            notices.append(notice)
    return notices, final_page, followups


def parse_listing(html: str, page: PageSpec) -> list[dict]:
    return read_listing(html, page)[0]


def parse_article(html: str) -> ArticleDocuments:
    parser = ArticleDocuments()
    parser.feed(html)
    parser.close()
    return parser


def article_documents(parser: ArticleDocuments) -> list[dict]:
    links = dict.fromkeys(url for href in parser.documents if (url := document_url(href)))
    return [{"label": "Listed official document", "url": url} for url in links]


def cite_article_documents(notice: dict, parser: ArticleDocuments) -> None:
    notice["linked_notices"] = article_documents(parser)
    # Some older articles link Word originals or predate Tenders_Purchase.
    # Cite the published locator for manual review only. Do not request the
    # attachment or use the embedded third-party document viewer.
    manual = {}
    for href in parser.documents:
        try:
            target = urlsplit(urljoin(ORIGIN + "/", href))
        except ValueError:
            continue
        path = unquote(target.path)
        if (
            target.scheme != "https" or target.netloc != "skims.ac.in" or target.query or target.fragment
            or not path.isprintable()
            or not re.fullmatch(r"/images/(?:Tenders|documents)/[^/\\?#%]{1,240}\.(?:pdf|docx?)", path, re.I)
        ):
            continue
        url = ORIGIN + quote(path, safe="/")
        manual[url] = {"url": url, "format": path.rsplit(".", 1)[1].lower()}
    if manual:
        notice["manual_attachments"] = list(manual.values())


def enrich_documents(notice: dict, html: str) -> None:
    parser = parse_article(html)
    if parser.title != notice["listing_title"]:
        raise ValueError("The SKIMS article identity does not match its listing.")
    cite_article_documents(notice, parser)


def article_fetch_error(body: bytes) -> FetchError:
    if has_captcha(body.decode("utf-8", errors="replace")):
        return FetchError("CAPTCHA_REQUIRED", "SKIMS requested a CAPTCHA for a notice.")
    return FetchError("PARSE_ERROR", "The SKIMS notice no longer matches its listing.")


class SKIMSAdapter(InstitutionalListingAdapter):
    def __init__(self):
        super().__init__(
            SOURCE, PAGES, parse_listing, "skims-materials-management-v1",
            "SKIMS Soura Imports and Purchase I and II registers, first page in Quick and published archive pages in Deep. "
            "Quick checks up to three relevant articles. Deep and Comprehensive checkpoint further relevant articles. "
            "Bid files, amendments and schedules require separate evidence checks through the issuing portal.",
        )

    def plan(self):
        return list(QUICK_PAGES)

    def plan_deep(self):
        return list(PAGES)

    def accepts_page(self, page):
        if super().accepts_page(page):
            return True
        if page is None:
            return False
        if article := ARTICLE_KEY.fullmatch(page.key):
            register, ordinal, slot, notice_id, _ = article.groups()
            parent = archive_page(register, int(ordinal))
            category = next(category for key, category, _, _ in REGISTERS if key == register)
            return (
                page.number <= MAX_CHECKPOINT_NUMBER
                and page.number == article_number(parent.number, int(slot))
                and article_url(page.url, category) == (notice_id, page.url)
            )
        key = ARCHIVE_KEY.fullmatch(page.key)
        return bool(
            key and int(key[2]) > DEEP_PAGE_COUNT and page == archive_page(key[1], int(key[2]))
        )

    def fetch(self, page):
        if not self.accepts_page(page):
            raise FetchError("UNSUPPORTED_PAGE", "The requested page is outside the SKIMS archive.")
        check_robots(page.url, ROBOTS)
        listing = public_get(page.url, content_type="text/html", limit=HTML_LIMIT)
        if article := ARTICLE_KEY.fullmatch(page.key):
            return self.fetch_article(page, listing, article)
        try:
            notices, final_page, followups = read_listing(listing.decode("utf-8-sig"), page)
        except ValueError:
            if has_captcha(listing.decode("utf-8", errors="replace")):
                raise FetchError("CAPTCHA_REQUIRED", "SKIMS requested a CAPTCHA for a listing.") from None
            raise FetchError("PARSE_ERROR", "The SKIMS archive no longer matches its published register.") from None
        fingerprints = [sha256(listing).hexdigest()]
        total = len(listing)
        relevant = [(index, notice) for index, notice in enumerate(notices, 1) if needs_article(notice)]
        for _, notice in relevant[:INLINE_ARTICLES]:
            check_robots(notice["notice_url"], ROBOTS)
            body = public_get(notice["notice_url"], content_type="text/html", limit=HTML_LIMIT)
            try:
                enrich_documents(notice, body.decode("utf-8-sig"))
            except ValueError:
                raise article_fetch_error(body) from None
            fingerprints.append(sha256(body).hexdigest())
            total += len(body)
        ordinal = page.key.rsplit(":", 1)[1]
        article_pages = tuple(article_page(page, index, notice) for index, notice in relevant[INLINE_ARTICLES:])
        return FetchedPage(
            notices, total, stable_hash(*fingerprints), page, followups + article_pages,
            scope_limit=f"Publisher reports page {ordinal} of {final_page} in this register.",
        )

    def fetch_article(self, page: PageSpec, body: bytes, article: re.Match[str]) -> FetchedPage:
        _, _, _, notice_id, expected_title = article.groups()
        try:
            parsed = parse_article(body.decode("utf-8-sig"))
            notice = listing_notice(notice_id, page.url, parsed.title) if parsed.title else None
            if not notice or stable_hash(parsed.title) != expected_title or not needs_article(notice):
                raise ValueError("The SKIMS article identity does not match its listing.")
        except ValueError:
            raise article_fetch_error(body) from None
        cite_article_documents(notice, parsed)
        return FetchedPage(
            [notice], len(body), sha256(body).hexdigest(), page,
            scope_limit="Published SKIMS article and document links. This checkpoint retrieves HTML only.",
        )

    def persist(self, connection, result):
        persisted = super().persist(connection, result)
        if ARTICLE_KEY.fullmatch(result.page.key):
            # The parent listing already counted this canonical tender.
            return replace(persisted, candidates=0)
        return persisted


ADAPTER = SKIMSAdapter()
