"""Baba Farid University of Health Sciences tender and quotation register."""

from hashlib import sha256
import re

from .institutional import listed_date
from .institutional_candidates import NON_ACQUISITION, SUPPLEMENTAL, equipment_signals
from .listings import ListingAdapter, stable_hash
from .punjab_haryana_forms import ListingSession, read_form
from .tables import table_rows
from .types import FetchedPage, FetchError, PageSpec

SOURCE = "bfuhs"
LISTING = "https://examination.bfuhsonline.ac.in/onlinetender/tenderview.aspx"
PAGE = PageSpec("tenders-and-quotations", 1, LISTING)
HEADERS = ("Sr", "Dated", "Tender/Quotation", "")
GGSMCH = re.compile(
    r"\b(?:ggs\s*mch|(?:ggs|guru gobind singh) medical (?:college (?:and|&) )?hospital)\b", re.I,
)
EXCLUDE = re.compile(
    r"\b(?:spares?|repairing|flow sensors?|(?<!with )accessories|circuits?|cables?|replacement parts?|"
    r"annual maintenance|evaluation|pre[ -]?bid|registration of|AMC|CMC)\b", re.I,
)
GENERIC_EQUIPMENT = re.compile(r"quotations? for (?:the )?(?:purchase|procurement) of equipments?\.?", re.I)
PDF = re.compile(r"https://examination\.bfuhsonline\.ac\.in/OnlineTender/tender/(20[0-9]{2})/Tender_([1-9][0-9]*)\.pdf")
OPEN_DOCUMENT = re.compile(r"""window\.open\(['"]([^'"]+)['"]\)""")
SCOPE = (
    "BFUHS public tenders and quotations, including named Guru Gobind Singh Medical Hospital notices. "
    "The register mixes recent and historical entries. Published dates are not closing dates. "
    "Equipment leads use the individual View button. Delivery and amendments require independent evidence."
)


def document_route(value):
    return (value, "pdf") if isinstance(value, str) and PDF.fullmatch(value) else None


def view_target(index):
    return f"ctl00$ContentPlaceHolder1$gridview_notices$ctl{index + 2:02d}$Viewit"


def parse_register(html, page):
    rows = table_rows(html, "ContentPlaceHolder1_gridview_notices")
    if len(rows) < 2 or tuple(cell.text for cell in rows[0]) != HEADERS:
        raise ValueError("Missing BFUHS public tender rows or changed headings.")
    notices = []
    seen = set()
    for index, row in enumerate(rows[1:]):
        if (len(row) != 4 or row[3].text != "View"
                or row[3].links != [f"javascript:__doPostBack('{view_target(index)}','')"]):
            raise ValueError("The BFUHS notice and its View button could not be paired.")
        serial, date, title = (cell.text for cell in row[:3])
        published = listed_date(date, "%d-%m-%Y")
        if not re.fullmatch(r"[1-9][0-9]*", serial) or serial in seen or not published or not title:
            raise ValueError("BFUHS returned an ambiguous notice identity or date.")
        seen.add(serial)
        supplemental = bool(SUPPLEMENTAL.search(title) or re.search(r"\b(?:amendment|date extended)\b", title, re.I))
        eligible = not (supplemental or NON_ACQUISITION.search(title) or EXCLUDE.search(title))
        signals = equipment_signals(title, eligible)
        if eligible and GENERIC_EQUIPMENT.fullmatch(title):
            signals["potential_medical"] = True
        notices.append({
            "key": stable_hash(SOURCE, serial),
            "kind": "supplemental" if supplemental else "tender",
            "reference": None, "url": page.url, "listing_notice_id": serial,
            "listing_title": title, "listed_published_date": published,
            "listing_institution": "ggsmch" if GGSMCH.search(title) else SOURCE,
            "listing_section": "quotations" if re.search(r"\bquotations?\b", title, re.I) else "tenders",
            **signals,
        })
    return notices


def published_document(html, notice):
    links = OPEN_DOCUMENT.findall(html)
    if len(links) != 1:
        raise ValueError("BFUHS did not return a unique document for this notice.")
    # The View button appends a changing display timestamp. Only the exact
    # first-party PDF path, serial number and publication year are stable.
    url, separator, query = links[0].partition("?")
    if separator and not re.fullmatch(r"time=[0-9]{1,2}/[0-9]{1,2}/20[0-9]{2} [0-9]{1,2}:[0-9]{2}:[0-9]{2}", query):
        raise ValueError("Unexpected BFUHS document parameters.")
    match = PDF.fullmatch(url)
    if not match or match.groups() != (notice["listed_published_date"][:4], notice["listing_notice_id"]):
        raise ValueError("The BFUHS document differs from the published year or serial number.")
    return url


class BFUHSAdapter(ListingAdapter):
    def __init__(self):
        super().__init__(SOURCE, (PAGE,), parse_register, "bfuhs-tender-view-v1", SCOPE)

    def fetch(self, page):
        if not self.accepts_page(page):
            raise FetchError("UNSUPPORTED_PAGE", "The requested page is outside the BFUHS tender register.")
        session = ListingSession(LISTING)
        try:
            html = session.read()
            notices = parse_register(html, page)
            form = read_form(html, LISTING)
            if "__EVENTVALIDATION" not in form:
                raise ValueError("BFUHS did not supply the View form validation field.")
            for index, notice in enumerate(notices):
                if notice["categories"] or notice.get("potential_medical"):
                    response = session.read({**form, "__EVENTTARGET": view_target(index), "__EVENTARGUMENT": ""})
                    notice["url"] = published_document(response, notice)
        except ValueError as error:
            raise FetchError("PARSE_ERROR", str(error)) from None
        return FetchedPage(notices, session.byte_length, sha256(html.encode()).hexdigest(), page,
                           reported_results=len(notices), scope_limit=SCOPE)


ADAPTER = BFUHSAdapter()
