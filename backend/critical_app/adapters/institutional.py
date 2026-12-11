"""Parse reviewed public tender listings from institutional publishers."""

from dataclasses import replace
from datetime import datetime
import re
from urllib.parse import parse_qsl, quote, unquote, urlencode, urljoin, urlsplit, urlunsplit

from .institutional_candidates import SUPPLEMENTAL, equipment_signals
from .listings import ListingAdapter, excluded_institution, stable_hash
from .tables import PublicTable, table_rows
from .types import PageSpec

UHSR_SOURCE = "uhsr-rohtak"
UHSR_URL = "https://uhsr.ac.in/tenders"
UHSR_HEADERS = ("S. NO.", "Title", "Tender Number", "Department", "Start Date", "End Date", "Action")
IGMC_SOURCE = "igmc-shimla"
IGMC_URL = "https://igmcshimla.edu.in/meta/meta_tender.jsp"
IGMC_HEADERS = ("Tender Description", "Last Date", "Tender Document", "(If Any)")

def listed_date(value: str, date_format: str) -> str | None:
    try:
        return datetime.strptime(value, date_format).date().isoformat()
    except ValueError:
        return None


class UHSRTenderTable(PublicTable):
    def handle_starttag(self, tag, attrs):
        if tag == "table" and not self.depth:
            classes = set((dict(attrs).get("class") or "").split())
            if {"views-table", "views-view-table", "cols-7"} <= classes:
                attrs = [*attrs, ("id", self.table_id)]
        super().handle_starttag(tag, attrs)


def uhsr_document_url(listing: str, href: str) -> str | None:
    try:
        document = urlsplit(urljoin(listing, href))
    except ValueError:
        return None
    path = unquote(document.path)
    if (document.scheme, document.netloc) != ("https", "uhsr.ac.in") or document.query or document.fragment:
        return None
    if not re.fullmatch(r"/sites/default/files/[0-9]{4}-(?:0[1-9]|1[0-2])/[^/\\?#%]{1,240}\.pdf", path, re.I):
        return None
    if not path.isprintable():
        return None
    return urlunsplit(("https", document.netloc, quote(path, safe="/"), "", ""))


def parse_uhsr(html: str, page: PageSpec) -> list[dict]:
    table = UHSRTenderTable("uhsr-tenders")
    table.feed(html)
    table.close()
    if not table.closed or not table.rows or tuple(cell.text for cell in table.rows[0]) != UHSR_HEADERS:
        raise ValueError("The UHSR tender listing headers changed.")

    notices = []
    for row in table.rows[1:]:
        if len(row) != len(UHSR_HEADERS) or not row[0].text.isdecimal() or not row[1].text:
            raise ValueError("A UHSR tender row has an unexpected layout.")
        title, reference = row[1].text, row[2].text or None
        if excluded_institution(f"{reference or ''} {title}"):
            continue
        links = {href: uhsr_document_url(page.url, href) for href in row[6].links}
        documents = list(dict.fromkeys(url for url in links.values() if url))
        start_date = listed_date(row[4].text, "%d/%m/%Y")
        end_date = listed_date(row[5].text, "%d/%m/%Y")
        if start_date and end_date and end_date < start_date:
            end_date = None
        notices.append({
            "key": stable_hash(UHSR_SOURCE, documents[0] if documents else f"{reference or ''} {title}"),
            "kind": "supplemental" if SUPPLEMENTAL.search(title) else "tender",
            "reference": reference,
            "url": documents[0] if documents else page.url,
            "linked_notices": [{"label": "Additional listed document", "url": url} for url in documents[1:]],
            "unreviewed_related_count": sum(url is None for url in links.values()),
            "listed_start_date": start_date,
            "listed_end_date": end_date,
            "listed_end_date_text": row[5].text or None,
            **equipment_signals(title, bool(documents)),
        })
    return notices


def igmc_document(listing: str, href: str) -> tuple[str, str] | None:
    try:
        document = urlsplit(urljoin(listing, href))
        fields = parse_qsl(document.query, max_num_fields=2, keep_blank_values=True)
    except ValueError:
        return None
    if (document.scheme, document.netloc, document.path) != (
        "https", "igmcshimla.edu.in", "/meta/download_tender.jsp",
    ) or document.fragment:
        return None
    if len(fields) != 2 or {name for name, _ in fields} != {"idk1", "val1"}:
        return None
    values = dict(fields)
    notice_id, filename = values["idk1"], values["val1"]
    if not re.fullmatch(r"[1-9][0-9]{0,11}", notice_id) or not filename.isprintable():
        return None
    if not re.fullmatch(r"[^/\\?#%&=]{1,240}\.pdf", filename, re.I):
        return None
    query = urlencode((("idk1", notice_id), ("val1", filename)), quote_via=quote)
    return notice_id, urlunsplit(("https", document.netloc, document.path, query, ""))


def parse_igmc(html: str, page: PageSpec) -> list[dict]:
    rows = table_rows(html, "simple-table")
    if (len(rows) < 2 or len(rows[0]) != 1
            or tuple(cell.text for cell in rows[1]) != IGMC_HEADERS):
        raise ValueError("The IGMC tender listing headers changed.")

    notices = []
    for row in rows[2:]:
        if len(row) != len(IGMC_HEADERS) or not row[0].text or len(row[2].links) != 1:
            raise ValueError("An IGMC tender row has an unexpected layout.")
        title = row[0].text
        if excluded_institution(title):
            continue
        document = igmc_document(page.url, row[2].links[0])
        if document is None:
            raise ValueError("An IGMC tender row has an unexpected primary notice link.")
        notice_id, primary_url = document
        documents = [primary_url]
        for href in row[3].links:
            attachment = igmc_document(page.url, href)
            if attachment and attachment[0] == notice_id and attachment[1] not in documents:
                documents.append(attachment[1])
        supplemental = bool(SUPPLEMENTAL.search(title))
        notices.append({
            "key": stable_hash(IGMC_SOURCE, notice_id),
            "kind": "supplemental" if supplemental else "tender",
            "reference": None,
            "listing_notice_id": notice_id,
            "url": primary_url,
            "linked_notices": [{"label": "Listed technical document", "url": url} for url in documents[1:]],
            "listed_end_date": None if supplemental else listed_date(row[1].text, "%d-%b-%Y"),
            "listed_end_date_text": row[1].text or None,
            **equipment_signals(title, True),
        })
    return notices


class InstitutionalListingAdapter(ListingAdapter):
    def fetch(self, page: PageSpec):
        return replace(super().fetch(page), scope_limit=self.scope)


UHSR_ADAPTER = InstitutionalListingAdapter(
    UHSR_SOURCE, (PageSpec("tenders", 1, UHSR_URL),), parse_uhsr, "uhsr-tender-table-v2",
    "Public UHSR Rohtak tender table. Equipment candidates reflect notice titles. "
    "The separate quotations listing and historic coverage are outside this scan. "
    "Published PDFs for candidates are checked separately from the listing dates.",
)
IGMC_ADAPTER = InstitutionalListingAdapter(
    IGMC_SOURCE, (PageSpec("tenders", 1, IGMC_URL),), parse_igmc, "igmc-tender-table-v2",
    "Public IGMC Shimla View All tender table. Dates are listing dates. "
    "Published PDFs for candidates are checked separately. "
    "Unlinked amendments and the Himachal Pradesh eTenders organisation search need manual review.",
)
