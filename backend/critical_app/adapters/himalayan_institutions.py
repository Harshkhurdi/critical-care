"""Institutional registers at Tanda, Srinagar Garhwal and HNB Medical University."""

from collections import Counter
from html.parser import HTMLParser
import re
from urllib.parse import quote, unquote, urljoin, urlsplit

from critical_app.delivery_geography import HNB_BASE_HOSPITAL

from .institutional import InstitutionalListingAdapter, listed_date
from .north_institutions import factual_notice
from .listings import stable_hash
from .public_http import has_captcha
from .tables import Cell, PublicTable
from .types import PageSpec

TANDA = "https://rpgmc.ac.in/tenders/"
GARHWAL = "https://vcsgsrinagar.org/page/tendor"
UNIVERSITY = "https://hnbumu.ac.in/tenders.html"
PDF_PATHS = {
    "rpgmc.ac.in": r"/wp-content/uploads/20\d\d/(?:0[1-9]|1[0-2])/[^/]{1,240}\.pdf",
    "hnbumu.ac.in": r"/tender/20\d\d/[^/]{1,240}\.pdf",
}
HOSPITAL = re.compile(HNB_BASE_HOSPITAL, re.I)
NO_PURCHASE = re.compile(r"\b(?:for sale|sale of|unserviceable|condemnation|scrap|insulin pumps?)\b", re.I)
STAFFING = re.compile(r"\badvertisement notice for contractual positions\b", re.I)


def document_route(url: str) -> tuple[str, str] | None:
    """Limit unattended retrieval to first-party PDFs in the observed upload directories."""
    try:
        parsed = urlsplit(url)
        path = unquote(parsed.path, errors="strict")
    except ValueError:
        return None
    pattern = PDF_PATHS.get(parsed.netloc)
    if (parsed.scheme != "https" or not pattern or parsed.query or parsed.fragment
            or not url.isprintable() or not path.isprintable() or any(c in path for c in "\\%?#")
            or not re.fullmatch(pattern, path, re.I)):
        return None
    return f"https://{parsed.netloc}{quote(path, safe='/')}", "pdf"


def publication(page: PageSpec, cell: Cell, date: str | None) -> dict | None:
    documents = []
    for href in cell.links:
        try:
            target = urljoin(page.url, href)
            if urlsplit(target).netloc != urlsplit(page.url).netloc:
                continue
        except ValueError:
            continue
        route = document_route(target)
        if route and route[0] not in documents:
            documents.append(route[0])
    title = cell.text
    notice = factual_notice(page, title, documents[0] if documents else page.url, listed_date=date)
    if not notice:
        return None
    if not documents:
        # The college publishes some notices as text only or with legacy HTTP
        # and image links. Never pass the register itself off as an original.
        notice["key"] = stable_hash(page.url, date or "", title, *cell.links)
    notice["linked_notices"] = [{"url": url, "label": "Additional document"} for url in documents[1:]]
    notice["unreviewed_related_count"] = len(set(cell.links)) - len(documents)
    if not documents or NO_PURCHASE.search(title):
        notice["categories"] = []
        notice.pop("potential_medical", None)
    if title.casefold() == "notice" or NO_PURCHASE.search(title):
        notice["kind"] = "supplemental"
    if notice["kind"] == "tender" and re.search(r"\bquotations?\b", title, re.I):
        notice["kind"] = "quotation"
    return notice


class RegisterTable(PublicTable):
    """Read the single notice table inside the publisher's main content area."""

    def __init__(self, university: bool):
        super().__init__("institution-notices")
        self.university = university
        self.in_section = False
        self.complete = False

    def handle_comment(self, data):
        if self.university:
            if data.strip() == 'InstanceBeginEditable name="EditRegion1"':
                self.in_section = True
            elif data.strip() == "InstanceEndEditable" and self.in_section:
                self.in_section = False
                self.complete = True

    def handle_starttag(self, tag, attrs):
        if not self.university and tag == "main" and dict(attrs).get("id") == "main":
            self.in_section = True
        if not self.in_section:
            return
        if tag == "table" and not self.depth and (not self.university or not attrs):
            attrs = [*attrs, ("id", self.table_id)]
        super().handle_starttag(tag, attrs)

    def handle_endtag(self, tag):
        if not self.in_section:
            return
        super().handle_endtag(tag)
        if tag == "main" and not self.university:
            self.in_section = False
            self.complete = True


def parse_register(html: str, page: PageSpec) -> list[dict]:
    university = page.url == UNIVERSITY
    table = RegisterTable(university)
    table.feed(html)
    table.close()
    if not table.complete or not table.closed or not table.rows or has_captcha(html):
        raise ValueError("The complete institutional notice register was not available.")
    rows = table.rows
    if university:
        if len(rows) == 1 and len(rows[0]) == 1 and rows[0][0].text == "No New Tender" and not rows[0][0].links:
            return []
        date_format = "%d/%m/%Y"
    else:
        if [cell.text for cell in rows[0]] != ["Date", "Details"] or len(rows) < 2:
            raise ValueError("The Tanda register headers or row count changed.")
        rows = rows[1:]
        date_format = "%d.%m.%Y"
    notices = []
    for row in rows:
        if len(row) != 2 or not row[1].text:
            raise ValueError("An institutional notice lost its date or description column.")
        date = listed_date(row[0].text, date_format)
        if not date and (not university or row[0].text):
            raise ValueError("An institutional notice has an invalid publication date.")
        if STAFFING.search(row[1].text):
            continue
        notice = publication(page, row[1], date)
        if notice:
            notices.append(notice)
    frequencies = Counter(n["key"] for n in notices)
    for notice in notices:
        if frequencies[notice["key"]] > 1:
            notice["key"] = stable_hash(notice["key"], notice["listed_date"] or "", notice["listing_title"])
            notice["ambiguous_document_identity"] = True
            notice["categories"] = []
            notice["legal_notice"] = False
            notice.pop("potential_medical", None)
    return notices


class GarhwalSection(HTMLParser):
    """Read individual paragraphs under the college's Tender heading, excluding the gallery."""

    def __init__(self):
        super().__init__()
        self.heading = None
        self.tender = False
        self.in_section = False
        self.complete = False
        self.paragraph = None
        self.rows = []

    def handle_starttag(self, tag, attrs):
        attrs = dict(attrs)
        if tag == "h2":
            self.heading = []
        if tag == "section" and self.tender and "get-in-touch" in (attrs.get("class") or "").split():
            if self.in_section or self.complete:
                raise ValueError("The Garhwal tender section is duplicated.")
            self.in_section = True
        if not self.in_section:
            return
        if tag == "p":
            if self.paragraph is not None:
                raise ValueError("The Garhwal tenders are not separated.")
            self.paragraph = Cell()
        elif self.paragraph is not None:
            if tag == "a" and attrs.get("href"):
                self.paragraph.links.append(attrs["href"])
            elif tag == "br":
                self.paragraph.parts.append(" ")

    def handle_data(self, data):
        if self.heading is not None:
            self.heading.append(data)
        if self.paragraph is not None:
            self.paragraph.parts.append(data)

    def handle_endtag(self, tag):
        if tag == "h2" and self.heading is not None:
            self.tender = "".join(self.heading).strip().casefold() == "tender"
            self.heading = None
        if tag == "p" and self.paragraph is not None:
            if self.paragraph.text:
                self.rows.append(self.paragraph)
            self.paragraph = None
        if tag == "section" and self.in_section:
            self.in_section = False
            self.complete = True


def parse_garhwal(html: str, page: PageSpec) -> list[dict]:
    parser = GarhwalSection()
    parser.feed(html)
    parser.close()
    if not parser.complete or parser.paragraph or not parser.rows or has_captcha(html):
        raise ValueError("The complete Garhwal tender section was not available.")
    notices = []
    for row in parser.rows:
        if not re.search(r"\b(?:tenders?|quotations?|bids?|corrigendum|addendum|cancellation|e-?nit)\b", row.text, re.I):
            raise ValueError("A Garhwal listing paragraph needs review.")
        published = re.search(r"\bDate\s+(\d{2}-\d{2}-\d{4})\b", row.text, re.I)
        date = listed_date(published[1], "%d-%m-%Y") if published else None
        notice = publication(page, row, date)
        if notice:
            if HOSPITAL.search(row.text) and not re.search(r"\b(?:jammu|kashmir)\b", row.text, re.I):
                notice["listing_institution"] = "hnb-base-hospital"
            notices.append(notice)
    return notices


ADAPTERS = {
    key: InstitutionalListingAdapter(
        key, (PageSpec("tenders", 1, url),), parser, f"{key}-register-v1", scope,
    )
    for key, url, parser, scope in (
        ("rpgmc-tanda", TANDA, parse_register,
         "Tanda’s dated tender and quotation register. Only reviewed HTTPS PDFs support automatic document checks."),
        ("gmc-srinagar-garhwal", GARHWAL, parse_garhwal,
         "Garhwal college tender and quotation notices. HNB Base Hospital is identified only when explicitly named. "
         "State originals, delivery and status require separate verification."),
        ("hnbumu", UNIVERSITY, parse_register,
         "HNB Medical University tender register, separate from HNB Base Hospital. Only visible notices are read."),
    )
}
