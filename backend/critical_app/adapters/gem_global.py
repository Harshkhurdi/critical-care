"""Public GeM Global Tender Enquiry listing and its published pagination."""

from hashlib import sha256
import re

from . import gem
from . import gem_public_status as public_status
from .listings import ListingAdapter
from .types import FetchedPage, FetchError, PageSpec

ORIGIN = "https://bidplus-global.gem.gov.in"
LISTING = f"{ORIGIN}/"
SEARCH = f"{ORIGIN}/all-bids-data"
ROBOTS = f"{ORIGIN}/robots.txt"
QUARTER = re.compile(r"(?:Jan|Feb|Mar|Apr|May|Jun|Jul|Aug|Sep|Oct|Nov|Dec)Q[1-4][0-9]{2}")
GEM_GLOBAL_ORIGINAL = re.compile(rf"/showbidDocument/[1-9][0-9]{{0,17}}/{QUARTER.pattern}/[0-3]")
SCOPE = ("GeM Global Tender Enquiry ongoing listing and published result pages. "
         "Original documents and separate legal and delivery evidence are required to verify a bid.")


def page_at(ordinal):
    return PageSpec(f"gte:{ordinal}", ordinal, LISTING)


def document_link(row, route, identifier):
    quarter = gem.first_value(row, "qtr_dir")
    upload = gem.first_value(row, "b_is_new_upload")
    if not isinstance(quarter, str) or not QUARTER.fullmatch(quarter) or str(upload) not in {"0", "1", "2", "3"}:
        raise ValueError("Invalid GeM GTE document route.")
    return f"{ORIGIN}/{route}/{identifier}/{quarter}/{upload}"


def public_payload(ordinal):
    return public_status.search_payload(ordinal)


def verify_controls(html):
    controls = gem.SearchControls()
    controls.feed(html)
    if not (controls.has_keyword and controls.has_ongoing and "Global Tender Bid Listing" in html
            and SEARCH in html and "window.filter['bidStatusType'] = \"ongoing_bids\"" in html
            and "postdata['page'] = page" in html
            and re.search(r"onPageClick\s*:\s*function\s*\(pageNumber\)\s*\{[^}]*\bloadBids\(pageNumber\)", html)
            and re.search(r"['\"]ci_csrf_token['\"]\s*:\s*['\"]['\"]", html)):
        raise FetchError("PARSE_ERROR", "GeM GTE changed its public listing or result page controls.")


def submit(ordinal, *, reference=None):
    gem.check_robots(LISTING, ROBOTS)
    gem.check_robots(SEARCH, ROBOTS)
    opener, headers, html = gem.anonymous_form(LISTING)
    verify_controls(html)
    if reference is not None:
        public_status.check_search_controls(html, "ongoing_bids")
        for label, name in (("Start", "start"), ("End", "end")):
            if not all(part in html for part in (
                f"{name}_date_js = new Date(bidData.final_{name}_date_sort)",
                f"{name}_date_js.getUTCDate()", f"{name}_date_js.getUTCMonth()", f"{name}_date_js.getUTCFullYear()",
                f"{name}_date_js.toLocaleTimeString('en',{{ timeStyle: 'short', hour12: true, timeZone: 'UTC' }})",
                f"<strong>{label} Date:</strong>", f"+ {name}_date + ' (IST)</span>",
                "if(bidData.ba_is_global_tendering == 1)", "var doc_lbl = 'showbidDocument'",
                "doc_lbl + \"/\" + b_id+'/'+bidData.qtr_dir+'/'+bidData.b_is_new_upload",
            )):
                raise FetchError("PARSE_ERROR", "GeM GTE changed the published date, time zone, or original link.")
    return public_status.post_form(opener, headers, LISTING, SEARCH, ORIGIN, "ci_csrf_token", "",
                                   public_status.search_payload(ordinal, reference=reference))


def check_ongoing(reference):
    """Observe the independent GTE card, without clearing any amendments."""
    if not re.fullmatch(r"GEM/[0-9]{4}/B/[1-9][0-9]{0,17}", reference or ""):
        raise FetchError("UNSUPPORTED_ROUTE", "The GTE exact search requires a GeM bid number.")
    body = submit(1, reference=reference)
    digest = sha256(body).hexdigest()
    row = public_status.exact_row(body, reference)
    if not row or any(public_status.scalar(row, field) != value for field, value in (
            ("ba_is_global_tendering", "1"), ("b_bid_type", "1"), ("b_status", "1"), ("b_is_inactive", "0"))):
        return [], digest
    identifier = public_status.scalar(row, "b_id")
    if not identifier or not re.fullmatch(r"[1-9][0-9]{0,17}", identifier):
        return [], digest
    route_fields = {key: public_status.scalar(row, key) for key in ("qtr_dir", "b_is_new_upload")}
    try:
        original = document_link(route_fields, "showbidDocument", identifier)
    except ValueError:
        return [], digest
    start = public_status.source_clock(row, "final_start_date_sort")
    end = public_status.source_clock(row, "final_end_date_sort")
    if not start or not end or start >= end:
        return [], digest
    evidence = []
    for field, label, value in (
        ("gte_listing_status", "Global Tender Bid Listing", "Ongoing Bids"),
        ("gte_listed_start", "Start Date", start.strftime("%Y-%m-%d %H:%M IST")),
        ("gte_listed_end", "End Date", end.strftime("%Y-%m-%d %H:%M IST")),
    ):
        evidence.append(public_status.observation(field, value, "GeM GTE exact ongoing result",
                                                   f"{reference} — {label}: {value}", LISTING, digest))
    return [{"reference": reference, "url": original, "legal_evidence": evidence}], digest


class GeMGlobalAdapter(ListingAdapter):
    def __init__(self):
        super().__init__("gem-global", (page_at(1),), None, "gem-global-ongoing-v1", SCOPE)

    def accepts_page(self, page):
        return page is not None and page.number > 0 and page == page_at(page.number)

    def fetch(self, page):
        if not self.accepts_page(page):
            raise FetchError("UNSUPPORTED_PAGE", "The requested page is outside the verified GeM GTE listing.")
        body = submit(page.number)
        try:
            if gem.is_empty_advanced_result(body):
                notices, total = [], 0
            else:
                notices, total = gem.parse_result_page(body.decode("utf-8-sig"), page.number, document_link=document_link)
        except (ValueError, OverflowError, RecursionError):
            if gem.has_captcha(body.decode("utf-8", errors="replace")):
                raise FetchError("CAPTCHA_REQUIRED", "GeM requested human verification.") from None
            raise FetchError("PARSE_ERROR", "GeM GTE returned an unverified listing page.") from None
        if not notices and page.number > 1:
            raise FetchError("RESULT_SET_CHANGED", "GeM GTE no longer returns a previously reported page.")
        followups = (page_at(page.number + 1),) if page.number * gem.PAGE_SIZE < total else ()
        return FetchedPage(notices, len(body), sha256(body).hexdigest(), page, followups, total)
