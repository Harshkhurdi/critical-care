"""Parse the public tender page at Government Medical College Chamba."""

from html.parser import HTMLParser
import re
from urllib.parse import quote, unquote, urljoin, urlsplit, urlunsplit

from .institutional import InstitutionalListingAdapter
from .institutional_candidates import NON_ACQUISITION, SUPPLEMENTAL, equipment_signals
from .listings import excluded_institution, stable_hash
from .types import PageSpec

SOURCE = "gmc-chamba"
LISTING = "https://gmcchamba.edu.in/tenders/"
HEADING = "GOVT MEDICAL COLLEGE CHAMBA"
UPLOAD = re.compile(r"/wp-content/uploads/[0-9]{4}/(?:0[1-9]|1[0-2])/[^/\\?#%]{1,240}\.(pdf|jpe?g)", re.I)


class TenderSection(HTMLParser):
    def __init__(self):
        super().__init__()
        self.depth = 0
        self.heading: list[str] | None = None
        self.link: tuple[str, list[str]] | None = None
        self.headings: set[str] = set()
        self.links: list[tuple[str, str]] = []
        self.results: list[list[tuple[str, str]]] = []

    def handle_starttag(self, tag, attrs):
        attributes = dict(attrs)
        if tag == "section" and (self.depth or "boldSection" in (attributes.get("class") or "").split()):
            self.depth += 1
        if self.depth != 1:
            return
        if tag == "h2":
            self.heading = []
        elif tag == "a" and attributes.get("href"):
            self.link = (attributes["href"], [])

    def handle_data(self, data):
        if self.depth != 1:
            return
        if self.link is not None:
            self.link[1].append(data)
        if self.heading is not None:
            self.heading.append(data)

    def handle_endtag(self, tag):
        if self.depth == 1:
            if tag == "h2" and self.heading is not None:
                self.headings.add(" ".join("".join(self.heading).split()))
                self.heading = None
            elif tag == "a" and self.link is not None:
                self.links.append((self.link[0], " ".join("".join(self.link[1]).split())))
                self.link = None
        if tag == "section" and self.depth:
            self.depth -= 1
            if not self.depth:
                if HEADING in self.headings:
                    self.results.append(self.links)
                self.headings.clear()
                self.links = []


def chamba_attachment(href: str) -> tuple[str, str] | None:
    try:
        url = urlsplit(urljoin(LISTING, href))
        path = unquote(url.path)
    except ValueError:
        return None
    if (url.scheme, url.netloc) != ("https", "gmcchamba.edu.in") or url.query or url.fragment:
        return None
    match = UPLOAD.fullmatch(path)
    if not match or not path.isprintable():
        return None
    return urlunsplit(("https", url.netloc, quote(path, safe="/"), "", "")), match[1].lower()


def parse_chamba(html: str, page: PageSpec) -> list[dict]:
    parser = TenderSection()
    parser.feed(html)
    parser.close()
    if len(parser.results) != 1 or not parser.results[0]:
        raise ValueError("The Chamba tender section changed or is incomplete.")

    notices = {}
    for href, title in parser.results[0]:
        attachment = chamba_attachment(href)
        if not attachment or not title or excluded_institution(title):
            continue
        url, kind = attachment
        supplemental = bool(SUPPLEMENTAL.search(title))
        notices.setdefault(url, {
            "key": stable_hash(SOURCE, url),
            "kind": "supplemental" if supplemental else "tender",
            "reference": None,
            "url": url,
            "attachment_format": kind,
            **equipment_signals(title, kind == "pdf" and not NON_ACQUISITION.search(title)),
        })
    if not notices:
        raise ValueError("The Chamba tender section has no recognized first-party attachments.")
    return list(notices.values())


ADAPTER = InstitutionalListingAdapter(
    SOURCE, (PageSpec("tenders", 1, LISTING),), parse_chamba, "chamba-upload-links-v1",
    "Public GMC Chamba tender page and listed first-party PDF and image links. "
    "No archive navigation or separate correction feed is shown. "
    "PIN, site ownership, upload date and link labels do not verify delivery, legal bid status or a deadline.",
)
