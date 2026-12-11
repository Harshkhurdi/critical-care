"""Read procurement rows from GMC Amritsar's public notices register."""

from collections import Counter
import re
from urllib.parse import urljoin, urlsplit

from .institutional import InstitutionalListingAdapter, listed_date
from .institutional_candidates import NON_ACQUISITION, SUPPLEMENTAL, equipment_signals
from .listings import excluded_institution, stable_hash
from .tables import PublicTable
from .types import PageSpec

SOURCE_KEY = "gmc-amritsar"
LISTING = "https://www.gmc.edu.in/notices"
HEADERS = ("Title", "Link", "Type", "Created Date")
DOCUMENT_PATH = re.compile(r"/_files/ugd/([0-9a-f]{6}_[0-9a-f]{32})\.pdf")
PROCUREMENT_TYPE = re.compile(r"\b(?:n[ie][tq]|tenders?|quotations?|procurement|corrigendum)\b", re.I)
PROCUREMENT_TITLE = re.compile(
    r"\b(?:(?:notice \w+ )?(?:inviting|invitation (?:for|of)) (?:e[- ]?)?(?:tenders?|quotations?)"
    r"|(?:e[- ]?)?(?:tenders?|quotations?) (?:for|notice)|corrigendum|addendum)\b", re.I,
)


class AmritsarNoticesTable(PublicTable):
    def handle_starttag(self, tag, attrs):
        if tag == "table" and not self.depth:
            # This public view has one server-rendered table. Its visible header
            # provides a more stable contract than Wix's generated class names.
            attrs = [(key, value) for key, value in attrs if key != "id"]
            attrs.append(("id", self.table_id))
        super().handle_starttag(tag, attrs)


def amritsar_document_url(value: str) -> str | None:
    try:
        url = urlsplit(urljoin(LISTING, value))
    except (UnicodeError, ValueError):
        return None
    if (url.scheme, url.netloc) != ("https", "www.gmc.edu.in") or url.query or url.fragment:
        return None
    if DOCUMENT_PATH.fullmatch(url.path) is None:
        return None
    return url.geturl()


def parse_amritsar(html: str, page: PageSpec) -> list[dict]:
    table = AmritsarNoticesTable("gmc-amritsar-notices")
    table.feed(html)
    table.close()
    if not table.closed or len(table.rows) < 2 or tuple(cell.text for cell in table.rows[0]) != HEADERS:
        raise ValueError("The GMC Amritsar notices table changed or could not be retrieved.")
    notices = []
    for row in table.rows[1:]:
        if len(row) != len(HEADERS) or not row[0].text:
            raise ValueError("A GMC Amritsar notice has an unexpected layout.")
        title, _, kind, published = (cell.text for cell in row)
        if not (PROCUREMENT_TYPE.search(kind) or PROCUREMENT_TITLE.search(title)) or excluded_institution(title):
            continue
        links = {href for cell in row[:2] for href in cell.links}
        documents = sorted({url for href in links if (url := amritsar_document_url(href))})
        if len(documents) > 1:
            raise ValueError("The GMC Amritsar tender links disagree about the original.")
        document = documents[0] if documents else None
        if links and not document:
            raise ValueError("A GMC Amritsar tender links to an unreviewed host or path.")
        notices.append({
            "key": stable_hash(SOURCE_KEY, document or "", title, published),
            "reference": None,
            "kind": "supplemental" if SUPPLEMENTAL.search(title) else "tender",
            "listing_section": "notices",
            "url": document or page.url,
            "listed_published_date": listed_date(published, "%d/%m/%Y"),
            **equipment_signals(title, bool(document) and not NON_ACQUISITION.search(title)),
        })
    unique = list({notice["key"]: notice for notice in notices}.values())
    counts = Counter(notice["url"] for notice in unique)
    for notice in unique:
        if notice["url"] != page.url and counts[notice["url"]] > 1:
            notice["ambiguous_document_match"] = True
            notice["categories"] = []
            notice.pop("potential_medical", None)
    return unique


ADAPTER = InstitutionalListingAdapter(
    SOURCE_KEY, (PageSpec("notices", 1, LISTING),), parse_amritsar, "gmc-amritsar-notices-v1",
    "The first server-rendered page of GMC Amritsar's mixed notices table. Only procurement notices are saved. "
    "The publisher's archive and filtered results require separate review. Public PDF links have redirected "
    "to a document host that denied the application client access.",
)
