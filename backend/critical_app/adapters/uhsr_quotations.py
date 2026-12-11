"""Add public equipment quotations to the existing UHSR tenders adapter."""

from hashlib import sha256
from urllib.parse import urlsplit
import re

from .institutional import UHSR_ADAPTER, UHSR_SOURCE, InstitutionalListingAdapter, listed_date, parse_uhsr, uhsr_document_url
from .institutional_candidates import NON_ACQUISITION, equipment_signals
from .listings import excluded_institution, stable_hash
from .public_http import HTML_LIMIT, check_robots, has_captcha, public_get
from .tables import PublicTable
from .types import FetchedPage, FetchError, PageSpec

QUOTATIONS = "https://uhsr.ac.in/quotations"
HEADERS = ("S. NO.", "Title", "Post Date & Time", "Action")
PATIENT_SPECIFIC = re.compile(r"\b(?:patient|beneficiary)\b(?!\s+(?:monitors?|monitoring)\b)", re.I)


def quotation_page(index: int) -> PageSpec:
    suffix = f"?page={index}" if index else ""
    return PageSpec(f"quotations:{index + 1}", index + 2, QUOTATIONS + suffix)


class QuotationTable(PublicTable):
    def __init__(self):
        super().__init__("uhsr-quotations")
        self.next_links = []

    def handle_starttag(self, tag, attrs):
        attributes = dict(attrs)
        if tag == "table" and not self.depth:
            classes = set((attributes.get("class") or "").split())
            if {"views-table", "views-view-table", "cols-4"} <= classes:
                attrs = [*attrs, ("id", self.table_id)]
        if tag == "a" and "next" in (attributes.get("rel") or "").split():
            self.next_links.append(attributes.get("href"))
        super().handle_starttag(tag, attrs)


def parse_quotation_page(html: str, page: PageSpec) -> tuple[list[dict], int, tuple[PageSpec, ...]]:
    table = QuotationTable()
    table.feed(html)
    table.close()
    if not table.closed or not table.rows or tuple(cell.text for cell in table.rows[0]) != HEADERS:
        raise ValueError("The UHSR quotation table headers changed.")
    rows = table.rows[1:]
    index = page.number - 2
    expected_next = f"?page={index + 1}"
    if not rows or len(rows) > 10 or (table.next_links and (len(rows) != 10 or table.next_links != [expected_next])):
        raise ValueError("The UHSR quotation listing does not match its observed pagination.")
    notices = []
    identities = set()
    for sequence, row in enumerate(rows, 10 * index + 1):
        if len(row) != len(HEADERS) or row[0].text != str(sequence) or not row[1].text:
            raise ValueError("A UHSR quotation row has an unexpected layout.")
        title = row[1].text
        if PATIENT_SPECIFIC.search(title) or excluded_institution(title) or NON_ACQUISITION.search(title):
            continue
        signals = equipment_signals(title, True)
        if not any(signals.values()):
            continue
        documents = list(dict.fromkeys(
            url for href in row[3].links if (url := uhsr_document_url(page.url, href))
        ))
        if not documents:
            continue
        key = stable_hash(UHSR_SOURCE, documents[0])
        if key in identities:
            raise ValueError("The UHSR quotation page repeated the original document.")
        identities.add(key)
        notices.append({
            "key": key,
            "reference": None,
            "kind": "tender",
            "listing_section": "quotations",
            "url": documents[0],
            "linked_notices": [{"label": "Additional listed document", "url": url} for url in documents[1:]],
            "unreviewed_related_count": sum(uhsr_document_url(page.url, href) is None for href in row[3].links),
            "listed_published_date": listed_date(row[2].text.partition(" - ")[0], "%d/%m/%Y"),
            **signals,
        })
    followups = (quotation_page(index + 1),) if table.next_links and index < 9998 else ()
    return notices, len(rows), followups


class UHSRQuotationsAdapter(InstitutionalListingAdapter):
    def __init__(self):
        super().__init__(
            UHSR_SOURCE, UHSR_ADAPTER.pages, parse_uhsr, "uhsr-tenders-quotations-v1",
            "Public UHSR tenders and equipment quotations. Deep checks the publisher's quotation pager. "
            "Generic department and individual patient quotations require "
            "separate review. Dates and delivery are determined from formal evidence.",
        )

    def plan_deep(self):
        return [*self.plan(), quotation_page(0)]

    def accepts_page(self, page):
        if page is None:
            return False
        if page in self.pages:
            return True
        index = page.number - 2
        return 0 <= index <= 9998 and page == quotation_page(index)

    def fetch(self, page):
        if not self.accepts_page(page):
            raise FetchError("UNSUPPORTED_PAGE", "The requested page is outside the reviewed UHSR listings.")
        if page in self.pages:
            return super().fetch(page)
        check_robots(page.url, f"https://{urlsplit(QUOTATIONS).netloc}/robots.txt")
        body = public_get(page.url, content_type="text/html", limit=HTML_LIMIT)
        try:
            notices, count, followups = parse_quotation_page(body.decode("utf-8-sig"), page)
        except ValueError:
            if has_captcha(body.decode("utf-8", errors="replace")):
                raise FetchError("CAPTCHA_REQUIRED", "UHSR requested human verification.") from None
            raise FetchError("PARSE_ERROR", "The UHSR quotation register changed.") from None
        return FetchedPage(notices, len(body), sha256(body).hexdigest(), page, followups, count, self.scope)
