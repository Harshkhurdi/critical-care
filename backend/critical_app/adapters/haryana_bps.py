"""BPS Khanpur Kalan procurement notices in the official paged news register."""

from hashlib import sha256
import re
from urllib.parse import urljoin

from .institutional_candidates import NON_ACQUISITION, SUPPLEMENTAL, equipment_signals
from .listings import ListingAdapter, stable_hash
from .punjab_haryana_forms import ListingSession, read_form
from .tables import PublicTable
from .types import FetchedPage, FetchError, PageSpec

SOURCE = "bps-gmc"
LISTING = "https://bpsgmckhanpur.ac.in/news-details.aspx"
TARGET = "ctl00$ContentPlaceHolder1$gvData"
HEADERS = ("S No.", "News Title", "Download")
PAGE_SIZE = 25
NOTICE = re.compile(r"\b(?:quotations?|quotstions?|quotatons?|tenders?|procurement|purchase|NIQ|NIT)\b", re.I)
EXCLUDE = re.compile(
    r"\b(?:repairing|registration of|servicing|deputations?|recruitment|auction|evaluation|"
    r"spare parts?|(?<!with )accessories|(?:flow )?sensors?|circuits?|stand for|pads for|AMC|CMC)\b", re.I,
)
PAGER = re.compile(r"javascript:__doPostBack\('ctl00\$ContentPlaceHolder1\$gvData','Page\$([1-9][0-9]*)'\)")
SCOPE = (
    "BPS Government Medical College for Women, Khanpur Kalan. Procurement entries from the public News Detail "
    "table. Quick reads its first page and Deep follows the published page buttons. Notice dates, status, "
    "purchased items and delivery require the documents and any applicable amendments."
)


def listing_page(number):
    return PageSpec(f"procurement-news:{number}", number, LISTING)


def document_route(value):
    if isinstance(value, str) and re.fullmatch(
        r"https://bpsgmckhanpur\.ac\.in/rwe/documents/Doc_[0-9a-fA-F]{10}\.pdf", value,
    ):
        return value, "pdf"
    return None


class NewsTable(PublicTable):
    def __init__(self):
        super().__init__("ContentPlaceHolder1_gvData")
        self.pager = False
        self.buttons = set()
        self.current = []

    def handle_starttag(self, tag, attrs):
        attributes = dict(attrs)
        if self.depth == 1 and tag == "tr" and "pgr" in attributes.get("class", "").split():
            if self.pager:
                raise ValueError("Duplicate BPS pager.")
            self.pager = True
        if self.pager and self.depth == 2 and tag == "a":
            button = PAGER.fullmatch(attributes.get("href", ""))
            if not button:
                raise ValueError("The BPS page controls have changed.")
            self.buttons.add(int(button[1]))
        super().handle_starttag(tag, attrs)

    def handle_data(self, data):
        if self.pager and self.depth == 2 and data.strip().isdecimal():
            # Table text includes links as well as the unlinked current page.
            self.current.append(int(data.strip()))
        super().handle_data(data)


def parse_news(html, number):
    table = NewsTable()
    table.feed(html)
    table.close()
    if not table.closed or not table.rows or tuple(cell.text for cell in table.rows[0]) != HEADERS:
        raise ValueError("Missing BPS public news table or changed column headings.")
    rows = table.rows[1:]
    if table.pager:
        if (not rows or len(rows.pop()) != 1 or set(table.current) - table.buttons != {number}
                or not table.buttons or (any(n > number for n in table.buttons) and number + 1 not in table.buttons)):
            raise ValueError("BPS returned an unexpected page or incomplete controls.")
    elif number != 1 or len(rows) >= PAGE_SIZE:
        raise ValueError("BPS omitted its pagination controls.")
    if not 0 < len(rows) <= PAGE_SIZE or (number + 1 in table.buttons and len(rows) != PAGE_SIZE):
        raise ValueError("Incomplete BPS result page.")
    notices = []
    for serial, row in enumerate(rows, (number - 1) * PAGE_SIZE + 1):
        if len(row) != 3 or row[0].text != str(serial) or not row[1].text:
            raise ValueError("The BPS register skipped or repeated a row.")
        title = row[1].text
        if not NOTICE.search(title):
            continue
        if len(row[2].links) != 1:
            raise ValueError("A BPS procurement notice lacks a unique download.")
        route = document_route(urljoin(LISTING, row[2].links[0]))
        if not route:
            raise ValueError("A BPS notice uses an unreviewed document route.")
        supplemental = bool(SUPPLEMENTAL.search(title) or re.search(r"\b(?:amendment|date extended)\b", title, re.I))
        eligible = not (supplemental or NON_ACQUISITION.search(title) or EXCLUDE.search(title))
        notices.append({
            "key": stable_hash(SOURCE, route[0]),
            "kind": "supplemental" if supplemental else "tender",
            "reference": None, "url": route[0], "listing_title": title,
            "listing_section": "quotations" if re.search(r"\bquot", title, re.I) else "tenders",
            **equipment_signals(title, eligible),
        })
    return notices, table.buttons, len(rows)


class BPSAdapter(ListingAdapter):
    def __init__(self):
        super().__init__(SOURCE, (listing_page(1),), self.parse_notices, "bps-procurement-news-v1", SCOPE)

    @staticmethod
    def parse_notices(html, page):
        return parse_news(html, page.number)[0]

    def accepts_page(self, page):
        return page is not None and page.number > 0 and page == listing_page(page.number)

    def fetch(self, page):
        if not self.accepts_page(page):
            raise FetchError("UNSUPPORTED_PAGE", "This is outside the BPS public news register.")
        session = ListingSession(LISTING)
        try:
            html = session.read()
            number = 1
            while True:
                notices, buttons, count = parse_news(html, number)
                if number == page.number:
                    break
                # ASP.NET renders a group of page buttons plus the next group's first page.
                # Resume from a fresh form and submit only controls displayed on that form.
                number = max(n for n in buttons if number < n <= page.number)
                html = session.read({
                    **read_form(html, LISTING), "__EVENTTARGET": TARGET, "__EVENTARGUMENT": f"Page${number}",
                })
        except ValueError as error:
            raise FetchError("PARSE_ERROR", f"BPS news register could not verify the requested page. {error}") from None
        followups = (listing_page(number + 1),) if number + 1 in buttons else ()
        return FetchedPage(notices, session.byte_length, sha256(html.encode()).hexdigest(), page,
                           followups, count, SCOPE)


ADAPTER = BPSAdapter()
