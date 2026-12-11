"""Public tenders and auctions issued by SHKM Nuh and GMC Narnaul."""

from datetime import datetime
import re
from urllib.parse import parse_qsl, urljoin, urlsplit

from .institutional import InstitutionalListingAdapter
from .institutional_candidates import NON_ACQUISITION, SUPPLEMENTAL, equipment_signals
from .listings import excluded_institution, stable_hash
from .tables import PublicTable
from .types import PageSpec

SOURCE = "shkm-gmc"
LISTING = "https://gmcmewat.ac.in/Tender"
HEADERS = ("S. No.", "Reference Number / Tender ID", "Tender / Auction Title",
           "Published Date", "Closing / Auction Date", "Details")
RECORD_COUNT = re.compile(r"Number of Records\s*:\s*([0-9]{1,5})\b")
NON_PURCHASE = re.compile(r"\b(?:auction|pre[- ]bid meeting|amc|cmc|spares?|accessor(?:y|ies))\b|नीलामी", re.I)


class SHKMTenderTable(PublicTable):
    def handle_starttag(self, tag, attrs):
        if tag == "table" and not self.depth:
            classes = set((dict(attrs).get("class") or "").split())
            if {"table-responsive", "table-condensed", "w3-hoverable"} <= classes:
                attrs = [*attrs, ("id", self.table_id)]
        super().handle_starttag(tag, attrs)


def shkm_document(href: str) -> tuple[str, str] | None:
    try:
        url = urlsplit(urljoin(LISTING, href))
        parts = dict(parse_qsl(url.query, max_num_fields=2, strict_parsing=True))
    except ValueError:
        return None
    if (url.scheme, url.netloc, url.path) != ("https", "gmcmewat.ac.in", "/download.php") or url.fragment:
        return None
    notice_id = parts.get("id", "")
    if set(parts) != {"query", "id"} or parts["query"] != "details12" or not re.fullmatch(r"[1-9][0-9]{0,9}", notice_id):
        return None
    return notice_id, f"https://gmcmewat.ac.in/download.php?query=details12&id={notice_id}"


def listed_day(value: str) -> str | None:
    try:
        return datetime.strptime(value.split(maxsplit=1)[0], "%d-%b-%Y").date().isoformat()
    except (IndexError, ValueError):
        return None


def parse_shkm(html: str, page: PageSpec) -> list[dict]:
    table = SHKMTenderTable("shkm-tenders")
    table.feed(html)
    table.close()
    if not table.closed or not table.rows or tuple(cell.text for cell in table.rows[0]) != HEADERS:
        raise ValueError("The SHKM tender table headers changed.")
    count = RECORD_COUNT.findall(html)
    if len(count) != 1 or int(count[0]) != len(table.rows) - 1:
        raise ValueError("The SHKM tender table disagrees with its published record count.")

    notices = []
    keys = set()
    for number, row in enumerate(table.rows[1:], 1):
        if len(row) != len(HEADERS) or row[0].text != f"{number}." or not row[2].text:
            raise ValueError("An SHKM tender row has an unexpected layout.")
        title = re.split(r"\s+https?://", row[2].text, maxsplit=1)[0]
        reference = row[1].text if row[1].text.casefold() not in {"", "na", "n/a", "-"} else None
        if excluded_institution(f"{reference or ''} {title}"):
            continue
        links = [shkm_document(href) for href in row[5].links]
        documents = list(dict.fromkeys(link for link in links if link))
        if links and not documents:
            raise ValueError("An SHKM tender row has an unexpected download link.")
        notice_id, url = documents[0] if documents else (None, page.url)
        key = stable_hash(SOURCE, notice_id or f"{reference or ''} {title}")
        if key in keys:
            raise ValueError("A listing contains duplicate SHKM notice identities.")
        keys.add(key)
        supplemental = bool(SUPPLEMENTAL.search(title))
        start, end = listed_day(row[3].text), listed_day(row[4].text)
        purchase = not (NON_ACQUISITION.search(title) or NON_PURCHASE.search(title))
        notices.append({
            "key": key,
            "kind": "supplemental" if supplemental else "tender",
            "reference": reference,
            "listing_notice_id": notice_id,
            "listing_institution": "gmc-narnaul" if (reference or "").upper().startswith("MCGMC/") else None,
            "url": url,
            "linked_notices": [{"label": "Additional listed document", "url": link} for _, link in documents[1:]],
            "unreviewed_related_count": sum(link is None for link in links),
            "listed_start_date": start,
            "listed_end_date": end if not supplemental and (not start or not end or start <= end) else None,
            "listed_end_date_text": row[4].text or None,
            **equipment_signals(title, bool(documents) and purchase),
        })
    return notices


ADAPTER = InstitutionalListingAdapter(
    SOURCE, (PageSpec("tenders", 1, LISTING),), parse_shkm, "shkm-tender-table-v1",
    "Public SHKM Nuh tender and auction table, including posted notices from GMC Narnaul. "
    "Only the displayed rows and first-party attachments are covered. "
    "The table can display stale or conflicting dates. Publisher identity and dates from this listing do not verify delivery or legal bid status. "
    "External Haryana eTenders records, archives, and unlinked amendments require separate verification.",
)
