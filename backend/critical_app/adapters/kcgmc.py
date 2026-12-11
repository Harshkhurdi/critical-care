"""Read the public Kalpana Chawla Government Medical College tender listing."""

from datetime import datetime
import re
from urllib.parse import urljoin, urlsplit

from .listings import ListingAdapter, matches_for, stable_hash
from .tables import PublicTable
from .types import PageSpec

SOURCE_KEY = "kcgmc-karnal"
ORIGIN = "https://kcgmc.edu.in"
LISTING = f"{ORIGIN}/Tender/Tender"
HEADERS = ("Sr. No.", "Title", "Opening Date", "Closing Date", "DETAILS")
TABLE_CLASSES = {"table", "table-responsive", "table-striped", "table-bordered"}
NOTICE_PATH = re.compile(r"/Tender/ShowPDF/([0-9]{1,12})")


class KCGMCTable(PublicTable):
    def handle_starttag(self, tag, attrs):
        if tag == "table" and not self.depth:
            classes = (dict(attrs).get("class") or "").split()
            if TABLE_CLASSES.issubset(classes):
                attrs = [*attrs, ("id", self.table_id)]
        super().handle_starttag(tag, attrs)


def listed_date(text: str) -> str | None:
    try:
        return datetime.strptime(text, "%d-%b-%Y").date().isoformat()
    except ValueError:
        return None


def parse_kcgmc(html: str, page: PageSpec) -> list[dict]:
    table = KCGMCTable("kcgmc-tenders")
    table.feed(html)
    table.close()
    if not table.closed or not table.rows or tuple(cell.text for cell in table.rows[0]) != HEADERS:
        raise ValueError("The KCGMC tender listing headers changed.")
    notices = []
    for row in table.rows[1:]:
        if len(row) != len(HEADERS) or not row[1].text or len(row[4].links) != 1:
            raise ValueError("A KCGMC tender listing row has an unexpected layout.")
        document = urlsplit(urljoin(page.url, row[4].links[0]))
        match = NOTICE_PATH.fullmatch(document.path)
        if (document.scheme, document.netloc) != ("https", "kcgmc.edu.in") or document.query or not match:
            raise ValueError("A KCGMC tender listing row has an unexpected notice link.")
        notice_id = match[1]
        start_date, end_date = listed_date(row[2].text), listed_date(row[3].text)
        notices.append({
            "key": stable_hash(SOURCE_KEY, notice_id),
            "reference": None,
            "listing_notice_id": notice_id,
            "url": f"{ORIGIN}{document.path}",
            "categories": matches_for(row[1].text),
            "listed_start_date": start_date,
            "listed_end_date": end_date if not start_date or not end_date or start_date <= end_date else None,
            "listed_end_date_text": row[3].text,
        })
    if not notices:
        raise ValueError("No notices were found in the KCGMC tender listing.")
    return notices


class KCGMCAdapter(ListingAdapter):
    def __init__(self):
        super().__init__(
            SOURCE_KEY,
            (PageSpec("tenders", 1, LISTING),),
            parse_kcgmc,
            "kcgmc-tenders-v1",
            "Public KCGMC Karnal tenders page. Equipment candidates come from listing titles. "
            "Notice documents, quotations and the separate archive require manual review.",
        )
