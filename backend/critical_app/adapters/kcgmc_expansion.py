"""Add KCGMC's archive and document viewer to its existing tender listing."""

from html.parser import HTMLParser
import re
from urllib.parse import parse_qsl, urljoin, urlsplit

from .institutional import InstitutionalListingAdapter
from .institutional_candidates import SUPPLEMENTAL, is_medical_package
from .kcgmc import HEADERS, LISTING, NOTICE_PATH, ORIGIN, SOURCE_KEY, KCGMCTable, listed_date, parse_kcgmc
from .listings import stable_hash
from .public_http import HTML_LIMIT, check_robots, has_captcha, public_get
from .types import FetchError, PageSpec

ACTIVE_PAGE = PageSpec("tenders", 1, LISTING)
ARCHIVE_PAGE = PageSpec("tender-archive", 2, f"{ORIGIN}/Tender/TenderArchive")
ARCHIVE_REF = re.compile(r"\bHSCC/KCGMC/Medical Equipment/[0-9-]+/[A-Z0-9-]+\b", re.I)
AMENDMENT = re.compile(r"\bamendment\b", re.I)


def kcgmc_viewer_id(value: str) -> str | None:
    try:
        url = urlsplit(value)
    except (UnicodeError, ValueError):
        return None
    match = NOTICE_PATH.fullmatch(url.path)
    if (url.scheme, url.netloc) == ("https", "kcgmc.edu.in") and match and not (url.query or url.fragment):
        return match[1]
    return None


class KCGMCViewer(HTMLParser):
    def __init__(self):
        super().__init__()
        self.viewers = []

    def handle_starttag(self, tag, attrs):
        src = dict(attrs).get("src")
        if tag == "iframe" and src:
            url = urlsplit(urljoin(ORIGIN + "/", src))
            if url.path == "/web/viewer.html":
                self.viewers.append(url)


def parse_kcgmc_viewer(html: str, viewer_url: str) -> str:
    notice_id = kcgmc_viewer_id(viewer_url)
    viewer = KCGMCViewer()
    viewer.feed(html)
    viewer.close()
    if notice_id is None or len(viewer.viewers) != 1:
        raise ValueError("The KCGMC response did not contain exactly one recognized viewer.")
    url, = viewer.viewers
    if (url.scheme, url.netloc, url.fragment) != ("https", "kcgmc.edu.in", ""):
        raise ValueError("The KCGMC viewer points outside the institutional site.")
    path = f"KCGMCEnglishAttch/{notice_id}.pdf"
    if parse_qsl(url.query, strict_parsing=True, max_num_fields=1) != [("file", f"../{path}")]:
        raise ValueError("The KCGMC viewer does not match the published notice ID.")
    return f"{ORIGIN}/{path}"


def fetch_kcgmc_document_viewer(value: str) -> str:
    if kcgmc_viewer_id(value) is None:
        raise FetchError("UNSUPPORTED_ROUTE", "The KCGMC viewer URL is outside the reviewed route.")
    check_robots(value, f"{ORIGIN}/robots.txt")
    body = public_get(value, content_type="text/html", limit=HTML_LIMIT)
    try:
        return parse_kcgmc_viewer(body.decode("utf-8-sig"), value)
    except ValueError:
        if has_captcha(body.decode("utf-8", errors="replace")):
            raise FetchError("CAPTCHA_REQUIRED", "KCGMC requested human verification.") from None
        raise FetchError("PARSE_ERROR", "The KCGMC attachment viewer changed.") from None


def parse_kcgmc_archive(html: str, page: PageSpec) -> list[dict]:
    table = KCGMCTable("kcgmc-tender-archive")
    table.feed(html)
    table.close()
    if not table.closed or not table.rows or tuple(cell.text for cell in table.rows[0]) != HEADERS:
        raise ValueError("The KCGMC tender archive headers changed.")
    notices = []
    for row in table.rows[1:]:
        if len(row) != len(HEADERS) or not row[1].text or len(row[4].links) > 1:
            raise ValueError("A KCGMC archive row has an unexpected layout.")
        title = row[1].text
        viewer_url = urljoin(page.url, row[4].links[0]) if row[4].links else page.url
        notice_id = kcgmc_viewer_id(viewer_url)
        if row[4].links and notice_id is None:
            raise ValueError("A KCGMC archive row has an unexpected viewer link.")
        reference = ARCHIVE_REF.search(title)
        supplemental = bool(SUPPLEMENTAL.search(title) or AMENDMENT.search(title))
        notices.append({
            "key": stable_hash(SOURCE_KEY, notice_id or f"{title} {row[2].text}"),
            "kind": "supplemental" if supplemental else "tender",
            "reference": reference[0] if reference else None,
            "listing_notice_id": notice_id,
            "listing_section": "archive",
            "url": viewer_url,
            "listed_start_date": listed_date(row[2].text),
            "listed_end_date": None,
            "listed_end_date_text": row[3].text or None,
            "categories": [],
        })
    if not notices:
        raise ValueError("No notices were found in the KCGMC tender archive.")
    return notices


def parse_expanded_kcgmc(html: str, page: PageSpec) -> list[dict]:
    if page == ARCHIVE_PAGE:
        return parse_kcgmc_archive(html, page)
    notices = parse_kcgmc(html, page)
    table = KCGMCTable("kcgmc-tenders")
    table.feed(html)
    table.close()
    for notice, row in zip(notices, table.rows[1:], strict=True):
        title = row[1].text
        if SUPPLEMENTAL.search(title) or AMENDMENT.search(title):
            notice.update(kind="supplemental", categories=[], listed_end_date=None)
        elif not notice["categories"] and is_medical_package(title):
            notice["potential_medical"] = True
    return notices


class ExpandedKCGMCAdapter(InstitutionalListingAdapter):
    def __init__(self):
        super().__init__(
            SOURCE_KEY, (ACTIVE_PAGE, ARCHIVE_PAGE), parse_expanded_kcgmc, "kcgmc-tenders-v2",
            "Public KCGMC tender listing and Deep archive. The archive records historical notices and amendments. "
            "Individual notice PDFs are checked separately. Issuer portal status, unlinked amendments and the "
            "separate quotation service remain manual.",
        )

    def plan(self):
        return [ACTIVE_PAGE]

    def plan_deep(self):
        return list(self.pages)
