"""Scoped public listing adapters for four regional procurement publications."""

from collections import Counter
from html.parser import HTMLParser
import re
from urllib.parse import quote, unquote, urljoin, urlsplit

from .institutional import InstitutionalListingAdapter, listed_date
from .listings import stable_hash
from .north_institutions import factual_notice
from .tables import PublicTable
from .types import PageSpec

GMSH = "https://chdpr.gov.in/advertisments/tenders"
NHM = "https://nhm.hp.gov.in/tender"
SLBS = "https://www.slbsgmchmandi.com/tender"
MAMC = "https://mamc.edu.in/tenders/"
GMSH_BUYER = re.compile(r"\bgmsh\s*[-–]?\s*16\b|\bgeneral multi[ -]specialt(?:y|ity) hospital\b", re.I)
MAMC_AMENDMENT = re.compile(r"cor+igendum|amendment|dateextension", re.I)
SLBS_PDF = r"/public/pages/(?:[^/\\?#%]{1,100}/){0,5}[^/\\?#%]{1,240}\.pdf"


def local_link(listing, href, pattern):
    try:
        url = urlsplit(urljoin(listing, href))
        path = unquote(url.path, errors="strict")
    except ValueError:
        return None
    if (url.scheme != "https" or url.netloc != urlsplit(listing).netloc or url.query or url.fragment
            or not path.isprintable() or re.search(r"%2f", url.path, re.I) or "//" in path
            or any(part in {".", ".."} for part in path.split("/"))
            or not re.fullmatch(pattern, path, re.I)):
        return None
    return f"https://{url.netloc}{quote(path, safe='/')}"


def regional_document(value):
    """Nerchowk links approved PDFs from this public register's upload directory."""
    if not value.startswith("https://www.slbsgmchmandi.com/"):
        return None
    url = local_link(SLBS, value, SLBS_PDF)
    return (url, "pdf") if url else None


class NoticeTables(PublicTable):
    def __init__(self, headings):
        super().__init__("notice-register")
        self.headings = headings
        self.matches = []

    def handle_starttag(self, tag, attrs):
        if tag == "table" and not self.depth:
            attrs = [*attrs, ("id", self.table_id)]
        super().handle_starttag(tag, attrs)

    def handle_endtag(self, tag):
        super().handle_endtag(tag)
        if self.closed:
            if self.rows and tuple(cell.text.casefold() for cell in self.rows[0]) == self.headings:
                self.matches.append(self.rows[1:])
            self.closed = False
            self.rows = []


def reviewed_rows(html, headings):
    parser = NoticeTables(headings)
    parser.feed(html)
    parser.close()
    if len(parser.matches) != 1 or parser.depth:
        raise ValueError("The expected tender table is missing, ambiguous or incomplete.")
    return parser.matches[0]


def parse_gmsh(html, page):
    rows = reviewed_rows(html, ("title", "department", "date"))
    if not rows:
        raise ValueError("The Chandigarh publication has no dated register rows.")
    notices = {}
    for row in rows:
        if len(row) != 3 or not row[0].text or not row[1].text:
            raise ValueError("A Chandigarh publication row has an unexpected layout.")
        title = row[0].text
        if not GMSH_BUYER.search(title):
            continue
        day = listed_date(row[2].text, "%d-%m-%Y")
        links = [link for href in row[0].links
                 if (link := local_link(page.url, href, r"/advertisment/tenders/[1-9][0-9]{0,11}"))]
        if not day or len(set(links)) != 1:
            raise ValueError("A GMSH notice is missing its publication date or notice link.")
        url = links[0]
        notice = factual_notice(page, title, url, listed_date=day, listing_issuer="GMSH Sector 16")
        if notice:
            notice.update(categories=[], potential_medical=False, notice_url=url)
            notices[notice["key"]] = notice
    return list(notices.values())


def parse_nhm(html, page):
    rows = reviewed_rows(html, ("title",))
    notices = {}
    for row in rows:
        if len(row) != 1 or not row[0].text:
            raise ValueError("An NHM Himachal tender row has no title.")
        title = row[0].text
        links = [link for href in row[0].links
                 if (link := local_link(page.url, href, r"/(?:[^/\\?#%]{1,100}/){0,8}[^/\\?#%]{1,240}\.pdf"))]
        url = links[0] if len(set(links)) == 1 else page.url
        notice = factual_notice(page, title, url)
        if notice:
            notice.update(key=stable_hash("nhm-himachal", url, title), categories=[], potential_medical=False)
            notices[notice["key"]] = notice
    return list(notices.values())


def parse_slbs(html, page):
    rows = reviewed_rows(html, ("sr", "tender", "date of submission", "action"))
    notices = {}
    for row in rows:
        if len(row) != 4 or not row[1].text:
            raise ValueError("A Nerchowk tender row has an unexpected layout.")
        title = row[1].text
        deadline = listed_date(row[2].text, "%d-%m-%Y")
        links = list(dict.fromkeys(
            link for href in row[3].links
            if (link := local_link(page.url, href, SLBS_PDF))
        ))
        url = links[0] if len(links) == 1 else page.url
        notice = factual_notice(page, title, url, listed_end_date=deadline)
        if notice:
            notice.update(key=stable_hash("slbsgmch-nerchowk", url, title, deadline or ""),
                          categories=[], potential_medical=False)
            notices[notice["key"]] = notice
    return list(notices.values())


class MamcTenderLinks(HTMLParser):
    def __init__(self):
        super().__init__()
        self.heading = None
        self.section = False
        self.saw_section = False
        self.href = None
        self.label = []
        self.links = []

    def handle_starttag(self, tag, attrs):
        if tag in {"h1", "h2", "h3"}:
            self.heading = []
        if tag == "footer":
            self.section = False
        if tag == "a" and self.section:
            self.href = dict(attrs).get("href")
            self.label = []

    def handle_data(self, data):
        if self.heading is not None:
            self.heading.append(data)
        if self.href:
            self.label.append(data)

    def handle_endtag(self, tag):
        if tag in {"h1", "h2", "h3"} and self.heading is not None:
            self.section = tag == "h3" and " ".join("".join(self.heading).split()).casefold() == "tenders"
            self.saw_section |= self.section
            self.heading = None
        if tag == "a" and self.href:
            if title := " ".join("".join(self.label).split()):
                self.links.append((self.href, title))
            self.href = None


def parse_mamc(html, page):
    parser = MamcTenderLinks()
    parser.feed(html)
    parser.close()
    matches = {}
    for href, title in parser.links:
        url = local_link(page.url, href, r"/wp-content/uploads/20\d\d/(?:0[1-9]|1[0-2])/[^/\\?#%]{1,240}\.pdf")
        if url:
            matches[url, title] = factual_notice(page, title, url)
    if not parser.saw_section or not matches:
        raise ValueError("The Agroha register has no reviewed PDFs under the Tenders heading.")
    shared_urls = Counter(url for url, _ in matches)
    notices = []
    for (url, title), notice in matches.items():
        if not notice:
            continue
        # Titles sometimes describe the tender while the PDF itself is a corrigendum.
        if MAMC_AMENDMENT.search(unquote(urlsplit(url).path)):
            notice.update(kind="supplemental", legal_notice=True, categories=[], potential_medical=False)
        if shared_urls[url] > 1:
            notice.update(key=stable_hash("mamc-agroha", url, title), ambiguous_document_identity=True,
                          categories=[], potential_medical=False)
        notices.append(notice)
    return notices


ADAPTERS = {
    source: InstitutionalListingAdapter(source, (PageSpec("tenders", 1, url),), parser,
                                        "regional-public-notices-v1", scope)
    for source, url, parser, scope in (
        ("gmsh-sector16", GMSH, parse_gmsh, "GMSH Sector 16 notices from the Chandigarh public tenders index. "
         "The first page does not establish complete coverage or verify the original or legal status."),
        ("nhm-himachal", NHM, parse_nhm, "NHM Himachal's current tender table. Archive, originals and legal checks are separate."),
        ("slbsgmch-nerchowk", SLBS, parse_slbs, "Nerchowk's public tender table. Displayed submission dates carry no verified time."),
        ("mamc-agroha", MAMC, parse_mamc, "Titled PDFs in the public Agroha register. Image-only notices and legal checks remain separate."),
    )
}
