"""Public institutional listings in Jammu and Kashmir and Uttarakhand."""

from collections import Counter
from hashlib import sha256
from datetime import datetime
from html.parser import HTMLParser
import json
import re
from urllib.parse import quote, unquote, urljoin, urlsplit

from .institutional import InstitutionalListingAdapter
from .institutional_candidates import ACQUISITION, NON_ACQUISITION, SUPPLEMENTAL, equipment_signals
from .listings import excluded_institution, stable_hash
from .public_http import HTML_LIMIT, check_robots, public_get
from .tables import table_rows
from .types import FetchedPage, FetchError, PageSpec

KATHUA = "https://gmckathua.in/tenders.php"
ANANTNAG = "https://gmcanantnag.ac.in/Home/AllNotifications"
SRINAGAR = "https://www.gmcs.ac.in/TendersPage.aspx?catid=m9y/Wpxt/lA%3D"
NHM_JK = "https://jknhm.com/tender.php"
ALMORA = "https://ssjgimsralmora.org/tenders.html"
BARAMULLA = "https://www.gmcbaramulla.ac.in"
BARAMULLA_FEED = BARAMULLA + "/api/notificationsall/Tenders"
BARAMULLA_LISTING = BARAMULLA + "/notifications"
BARAMULLA_PAGE_SIZE = 5

DOCUMENT_PATHS = {
    "gmckathua.in": r"/pdf/[^/]{1,240}\.pdf",
    "gmcanantnag.ac.in": (
        r"/files/view/Uploads/Notifications/UserType_1/Category_1006/"
        r"[0-9a-f]{8}(?:-[0-9a-f]{4}){3}-[0-9a-f]{12}[^/]{0,180}\.pdf"
    ),
    "www.gmcs.ac.in": r"/Photos/[^/]{1,240}\.pdf",
    "jknhm.com": r"/pdf/[^/]{1,240}\.pdf",
    "ssjgimsralmora.org": r"/assets/admin/uploads/[^/]{1,240}\.pdf",
    "www.gmcbaramulla.ac.in": r"/storage/notifications/[^/]{1,240}\.pdf",
}
GEM_ID = re.compile(r"\bGEM/20[0-9]{2}/B/[0-9]{5,18}\b", re.I)
STATE_ID = re.compile(r"\b20[0-9]{2}_[A-Z0-9]+_[0-9]+_[0-9]+\b", re.I)
LOCAL_NIT = re.compile(r"\b(?:e-?NIT\s*(?:no\.?\s*)?)?[0-9]+(?:\([A-Z]\))?\s+GMCA\s+of\s+20[0-9]{2}\b", re.I)
ANCILLARY_NOTICE = re.compile(
    r"\b(?:auction|award|awarded|proprietary|clarification|technical evaluation|financial evaluation|"
    r"(?:technical|financial|price) (?:bid )?opening|bid opening|pre[ -]bid meeting|objections?)\b", re.I,
)
ACCESSORY = re.compile(r"\b(?:spares?|accessories|consumables|kits|probes|battery|batteries|cables?|circuits?)\b", re.I)
ORIGINAL_BID = re.compile(r"\b(?:GeM bid|bid invitation|notice inviting bids)\b", re.I)


def document_route(url: str) -> tuple[str, str] | None:
    """Recognize only reviewed first-party PDF URL shapes."""
    try:
        target = urlsplit(url)
    except ValueError:
        return None
    path = unquote(target.path)
    pattern = DOCUMENT_PATHS.get(target.netloc)
    if (
        target.scheme != "https" or not pattern or target.query or target.fragment
        or not path.isprintable() or any(char in path for char in ("\\", "%", "?", "#"))
        or not re.fullmatch(pattern, path, re.I)
    ):
        return None
    if target.netloc == "gmcanantnag.ac.in":
        # The file viewer takes one encoded upload path, not a path hierarchy.
        path = "/files/view/" + quote(path.removeprefix("/files/view/"), safe="")
    else:
        path = quote(path, safe="/")
    return f"https://{target.netloc}{path}", "pdf"


def linked_document(page: PageSpec, href: str) -> str | None:
    try:
        url = urljoin(page.url, href.strip())
        if urlsplit(url).netloc != urlsplit(page.url).netloc:
            return None
    except ValueError:
        return None
    route = document_route(url)
    return route[0] if route else None


def civil_date(value: str, pattern: str) -> str | None:
    try:
        return datetime.strptime(value, pattern).date().isoformat()
    except ValueError:
        return None


def factual_notice(page: PageSpec, title: str, pdf: str, **dates) -> dict | None:
    if excluded_institution(title):
        return None
    references = list(dict.fromkeys(
        ref.upper() for pattern in (GEM_ID, STATE_ID, LOCAL_NIT) for ref in pattern.findall(title)
    ))
    supplemental = bool(SUPPLEMENTAL.search(title) or ANCILLARY_NOTICE.search(title))
    candidate = bool(ACQUISITION.search(title) or ORIGINAL_BID.search(title)) and not (
        supplemental or NON_ACQUISITION.search(title) or ACCESSORY.search(title)
    )
    return {
        "key": stable_hash("institution-publication", pdf),
        "kind": "supplemental" if supplemental else "tender",
        "reference": references[0] if len(references) == 1 else None,
        "legal_notice": bool(SUPPLEMENTAL.search(title)),
        "listed_references": references,
        "listing_title": title,
        "notice_url": page.url,
        "url": pdf,
        **equipment_signals(title, candidate),
        **dates,
    }


class DocumentLinks(HTMLParser):
    """Track titled anchors only within an identified procurement section."""

    def __init__(self, tag: str, selector: str, value: str):
        super().__init__()
        self.tag = tag
        self.selector = selector
        self.value = value
        self.open_sections = 0
        self.closed = False
        self.depth = 0
        self.href = None
        self.parts: list[str] = []
        self.documents: list[tuple[str, str]] = []

    def handle_starttag(self, tag, attrs):
        attributes = dict(attrs)
        if tag == self.tag:
            if self.depth:
                self.depth += 1
            elif self.value in (attributes.get(self.selector) or "").split():
                self.depth = 1
                self.open_sections += 1
        if not self.depth:
            return
        if tag in {"a", "tr", "td"}:
            self.save_link()
        if tag == "a":
            self.href = attributes.get("href")
        if tag == "br" and self.href:
            self.parts.append(" ")

    def handle_data(self, data):
        if self.href:
            self.parts.append(data)

    def handle_endtag(self, tag):
        if tag in {"a", "td", "tr"}:
            self.save_link()
        if tag == self.tag and self.depth:
            self.depth -= 1
            if not self.depth:
                self.save_link()
                self.closed = True

    def save_link(self):
        if self.href and (title := " ".join("".join(self.parts).split())):
            self.documents.append((self.href, title))
        self.href = None
        self.parts = []


def read_document_links(html: str, page: PageSpec, section: tuple[str, str, str]) -> list[dict]:
    parser = DocumentLinks(*section)
    parser.feed(html)
    parser.close()
    if parser.open_sections != 1 or not parser.closed:
        raise ValueError("The expected procurement section is missing or truncated.")
    notices = {}
    for href, title in parser.documents:
        if (pdf := linked_document(page, href)) and (notice := factual_notice(page, title, pdf)):
            # Some old pages repeat a document with different content. Preserve
            # both citations as observations without inferring the shared identity.
            notices[pdf, title] = notice
    if not notices:
        raise ValueError("No official attachments were found in the procurement section.")
    citations = Counter(notice["url"] for notice in notices.values())
    for notice in notices.values():
        if citations[notice["url"]] > 1:
            notice["ambiguous_document_identity"] = True
            notice["categories"] = []
            notice.pop("potential_medical", None)
    return list(notices.values())


def parse_kathua(html: str, page: PageSpec) -> list[dict]:
    return read_document_links(html, page, ("div", "class", "doc-list"))


def parse_nhm_jk(html: str, page: PageSpec) -> list[dict]:
    return read_document_links(html, page, ("table", "class", "maintable"))


def parse_almora(html: str, page: PageSpec) -> list[dict]:
    return read_document_links(html, page, ("div", "class", "cms-content-body"))


def parse_srinagar(html: str, page: PageSpec) -> list[dict]:
    rows = table_rows(html, "example")
    expected = ("Start Date", "Tender Name", "End date", "View Doc.")
    if len(rows) < 2 or tuple(cell.text for cell in rows[0]) != expected:
        raise ValueError("The GMC Srinagar tender table headers changed.")
    notices = []
    for row in rows[1:]:
        if len(row) != len(expected) or not row[1].text or len(row[3].links) != 1:
            raise ValueError("A GMC Srinagar tender row changed.")
        pdf = linked_document(page, row[3].links[0])
        if not pdf:
            raise ValueError("A GMC Srinagar tender no longer links to a reviewed route.")
        notice = factual_notice(
            page, row[1].text, pdf, listed_start_date=civil_date(row[0].text, "%m/%d/%Y"),
            listed_end_date=civil_date(row[2].text, "%m/%d/%Y"),
        )
        if notice:
            notices.append(notice)
    return notices


class AnantnagTenderCards(HTMLParser):
    def __init__(self):
        super().__init__()
        self.depth = 0
        self.card = None
        self.field = None
        self.cards = []
        self.in_filter = False
        self.tenders_option = False

    def handle_starttag(self, tag, attrs):
        attributes = dict(attrs)
        classes = (attributes.get("class") or "").split()
        if tag == "select" and attributes.get("id") == "categoryFilter":
            self.in_filter = True
        if tag == "option" and self.in_filter and attributes.get("value") == "1006":
            self.tenders_option = True
        if tag == "div":
            if self.depth:
                self.depth += 1
            elif "notification-card" in classes and attributes.get("data-category") == "1006":
                self.depth = 1
                self.card = {"title": [], "date": [], "links": []}
        if not self.depth:
            return
        if tag == "h3" and "notification-title" in classes:
            self.field = "title"
        elif tag == "div" and "notification-date" in classes:
            self.field = "date"
        elif tag == "a" and (href := attributes.get("href")):
            self.card["links"].append(href)

    def handle_data(self, data):
        if self.field:
            self.card[self.field].append(data)

    def handle_endtag(self, tag):
        if tag == "select":
            self.in_filter = False
        if not self.depth:
            return
        if (tag == "h3" and self.field == "title") or (tag == "div" and self.field == "date"):
            self.field = None
        if tag == "div":
            self.depth -= 1
            if not self.depth:
                self.cards.append(self.card)
                self.card = None


def parse_anantnag(html: str, page: PageSpec) -> list[dict]:
    parser = AnantnagTenderCards()
    parser.feed(html)
    parser.close()
    if not parser.tenders_option or parser.depth or not parser.cards:
        raise ValueError("The expected GMC Anantnag tender archive is missing or truncated.")
    notices = {}
    for card in parser.cards:
        title = " ".join("".join(card["title"]).split())
        listed = " ".join("".join(card["date"]).split())
        documents = list(dict.fromkeys(
            pdf for href in card["links"] if (pdf := linked_document(page, href))
        ))
        if not title or not documents:
            raise ValueError("A GMC Anantnag tender card lacks a title or a reviewed link.")
        notice = factual_notice(page, title, documents[0], listed_date=civil_date(listed, "%B %d, %Y"))
        if notice:
            if documents[1:]:
                notice["linked_notices"] = [{"label": "Listed attachment", "url": pdf} for pdf in documents[1:]]
            notices[documents[0], title] = notice
    return list(notices.values())


def baramulla_page(number: int) -> PageSpec:
    return PageSpec(
        f"tenders:{number}", number,
        f"{BARAMULLA_FEED}?page={number}&limit={BARAMULLA_PAGE_SIZE}&search=",
    )


def baramulla_documents(value: str | None) -> list[dict]:
    if value is None or value == "":
        return []
    if not isinstance(value, str):
        raise ValueError("Baramulla sent an invalid document field.")
    files = json.loads(value) if value.startswith("[") else [{"download_link": value}]
    if not isinstance(files, list):
        raise ValueError("Baramulla sent invalid linked documents.")
    documents = {}
    for item in files:
        if not isinstance(item, dict) or not isinstance(item.get("download_link"), str):
            raise ValueError("Baramulla sent an invalid document locator.")
        route = document_route(f"{BARAMULLA}/storage/{item['download_link']}")
        if route:
            label = item.get("original_name")
            documents[route[0]] = {
                "label": label[:250] if isinstance(label, str) and label.strip() else "Listed official document",
                "url": route[0],
            }
    return list(documents.values())


def parse_baramulla(body: str, page: PageSpec) -> tuple[list[dict], int]:
    response = json.loads(body)
    if not isinstance(response, dict) or response.get("page") != page.number or response.get("limit") != BARAMULLA_PAGE_SIZE:
        raise ValueError("GMC Baramulla returned a different result page.")
    total, rows = response.get("total"), response.get("data")
    if type(total) is not int or total < 0 or not isinstance(rows, list) or len(rows) != min(
        BARAMULLA_PAGE_SIZE, max(0, total - BARAMULLA_PAGE_SIZE * (page.number - 1)),
    ):
        raise ValueError("The GMC Baramulla row count disagrees with its published pagination.")
    seen = set()
    notices = []
    for row in rows:
        if not isinstance(row, dict) or row.get("type") != "Tenders":
            raise ValueError("GMC Baramulla returned an unrelated category.")
        identifier, title = row.get("id"), row.get("subject")
        if type(identifier) is not int or identifier < 1 or identifier in seen or not isinstance(title, str) or not title.strip():
            raise ValueError("A GMC Baramulla result is missing a unique identity or subject.")
        seen.add(identifier)
        documents = baramulla_documents(row.get("file"))
        primary = documents[0]["url"] if documents else BARAMULLA_LISTING
        notice = factual_notice(page, " ".join(title.split()), primary)
        if not notice:
            continue
        notice.update(
            key=stable_hash("gmc-baramulla", str(identifier)), listing_notice_id=identifier,
            notice_url=BARAMULLA_LISTING, linked_notices=documents[1:],
        )
        if not documents:
            notice["categories"] = []
            notice.pop("potential_medical", None)
        notices.append(notice)
    return notices, total


class BaramullaAdapter(InstitutionalListingAdapter):
    def __init__(self):
        super().__init__(
            "gmc-baramulla", (baramulla_page(1),), parse_baramulla, "baramulla-tenders-v1",
            "GMC Baramulla’s public Tenders tab uses a five-row JSON feed with published page totals.",
        )

    def accepts_page(self, page: PageSpec | None) -> bool:
        return page is not None and 1 <= page.number <= 2147483647 and page == baramulla_page(page.number)

    def fetch(self, page: PageSpec) -> FetchedPage:
        if not self.accepts_page(page):
            raise FetchError("UNSUPPORTED_PAGE", "The requested page is outside the reviewed GMC Baramulla tender feed.")
        check_robots(page.url, BARAMULLA + "/robots.txt")
        body = public_get(page.url, content_type="application/json", limit=HTML_LIMIT)
        try:
            notices, total = parse_baramulla(body.decode("utf-8-sig"), page)
        except ValueError:
            raise FetchError("PARSE_ERROR", "The GMC Baramulla feed did not match its published format.") from None
        followups = (baramulla_page(page.number + 1),) if page.number * BARAMULLA_PAGE_SIZE < total else ()
        return FetchedPage(notices, len(body), sha256(body).hexdigest(), page, followups, reported_results=total)


ADAPTERS = {
    key: InstitutionalListingAdapter(key, (PageSpec("tenders", 1, url),), parser, "institution-tenders-v1", scope)
    for key, url, parser, scope in (
        ("gmc-kathua", KATHUA, parse_kathua, "GMC Kathua tender and auction notices with linked official PDFs."),
        ("gmc-anantnag", ANANTNAG, parse_anantnag, "GMC Anantnag’s published tender category in the notifications archive."),
        ("gmc-srinagar", SRINAGAR, parse_srinagar, "GMC Srinagar’s dated institutional tender notices and linked PDFs."),
        ("nhm-jk", NHM_JK, parse_nhm_jk, "NHM Jammu and Kashmir’s public tender register and linked originals."),
        ("gmc-almora", ALMORA, parse_almora, "GMC Almora’s institutional tender notices and linked PDFs."),
    )
}
ADAPTERS["gmc-baramulla"] = BaramullaAdapter()
