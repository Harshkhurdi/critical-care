"""Read public NIC rolling notices and bounded Closing Today listings."""

from datetime import date, datetime, timedelta
from hashlib import sha256
import re
from urllib.parse import parse_qsl, urljoin, urlsplit

from .institutional_candidates import equipment_signals
from .listings import ListingAdapter, stable_hash
from .nic_closing_form import close_within_week_fields, has_closing_scope, has_week_scope
from .nic_endpoints import PORTALS
from .nic_organisations import ORGANISATIONS, fetch_organisation, organisation_pages, parse_organisation_notices
from .nic_public_home import PUBLIC_HOME, fetch_public_home
from .nic_tender_fields import IST, TENDER_LABEL, listed_datetime
from .public_http import HTML_LIMIT, check_robots, has_captcha, public_session, public_form_post, public_get
from .tables import table_rows
from .types import FetchedPage, FetchError, PageSpec

LATEST_SCOPE = (
    "Observed the rolling latest notices and corrigenda on the public landing page. "
    "The wider tender search and individual notice documents remain unverified."
)
CLOSING_START = "page=FrontEndListTendersbyDate&service=page"
CLOSING_PAGE_SIZE = 10
CLOSING_PAGE_LIMIT = 2
WEEK_PAGE_LIMIT = 5
WEEK_SOURCES = {"hp-etenders", "haryana-etenders", "uttarakhand-etenders"}
CLOSING_HEADERS = (
    "S.No", "e-Published Date", "Bid Submission Closing Date", "Tender Opening Date",
    "Title and Ref.No./Tender ID", "Organisation Chain",
)
CLOSING_KEY = re.compile(r"closing-today:([0-9]{4}-[0-9]{2}-[0-9]{2}):([12])")
WEEK_KEY = re.compile(r"closing-week:([0-9]{4}-[0-9]{2}-[0-9]{2}):([1-5])")


def closing_page(source: str, day: str, ordinal: int) -> PageSpec:
    return PageSpec(f"closing-today:{day}:{ordinal}", ordinal + 1, f"{PORTALS[source]}?{CLOSING_START}")


def week_page(source: str, day: str, ordinal: int) -> PageSpec:
    return PageSpec(f"closing-week:{day}:{ordinal}", 100 + ordinal, f"{PORTALS[source]}?{CLOSING_START}")


def closing_page_link(entry_url: str, links: list[str], ordinal: int) -> str | None:
    expected = [
        ("component", "$TablePages.linkPage"), ("page", "FrontEndListTendersbyDate"),
        ("service", "direct"), ("session", "T"), ("sp", "AFrontEndListTendersbyDate,table"), ("sp", str(ordinal)),
    ]
    for link in links:
        try:
            url = urljoin(entry_url, link)
            parsed = urlsplit(url)
            fields = parse_qsl(parsed.query, keep_blank_values=True, max_num_fields=6)
        except ValueError:
            continue
        entry = urlsplit(entry_url)
        if (parsed.scheme, parsed.netloc, parsed.path, parsed.fragment) != (
            entry.scheme, entry.netloc, entry.path, "",
        ):
            continue
        if sorted(fields) == sorted(expected):
            return url
    return None


def parse_closing(html: str, source: str, day: str, ordinal: int, *, weekly=False, next_ordinal=None) -> tuple[list[dict], str | None]:
    entry_url = closing_page(source, day, 1).url
    if weekly and not has_week_scope(html):
        raise ValueError("The portal did not return the public seven-day closing list.")
    last_day = (date.fromisoformat(day) + timedelta(days=7)).isoformat() if weekly else day
    try:
        rows = table_rows(html, "table")
    except ValueError:
        empty_notice = re.search(r'<span\s+class="error"\s*>\s*No Tenders found\.\s*</span>', html)
        if (ordinal == 1 and empty_notice and (weekly or has_closing_scope(html))
                and not re.search(r'<table\b[^>]*\bid=["\']table["\']', html, re.I)):
            return [], None
        raise
    if not rows or tuple(cell.text for cell in rows[0]) != CLOSING_HEADERS:
        raise ValueError("The Closing Today table headers changed.")
    rows = rows[1:]
    pagination = rows.pop()[0].links if rows and len(rows[-1]) == 1 else []
    if not 1 <= len(rows) <= CLOSING_PAGE_SIZE:
        raise ValueError("The Closing Today table has an unexpected row count.")

    notices = []
    issuer_ids = set()
    first_number = (ordinal - 1) * CLOSING_PAGE_SIZE + 1
    for number, row in enumerate(rows, first_number):
        if len(row) != len(CLOSING_HEADERS) or row[0].text != f"{number}." or len(row[4].links) != 1:
            raise ValueError("The Closing Today result page has an unexpected row layout or page number.")
        label = TENDER_LABEL.fullmatch(row[4].text)
        published, closing, opening = (listed_datetime(cell.text) for cell in row[1:4])
        if not label or not published or not closing or not opening or not row[5].text:
            raise ValueError("A Closing Today row is missing its issuer ID, organisation or dates.")
        if not day <= closing[:10] <= last_day:
            raise ValueError("The portal returned a closing date outside the planned IST window." if weekly else
                             "The portal returned a closing date outside the planned IST day.")
        title, reference, issuer_id = (part.strip() for part in label.groups())
        if issuer_id in issuer_ids:
            raise ValueError("A Closing Today page repeats a tender ID.")
        issuer_ids.add(issuer_id)
        notices.append({
            "key": stable_hash(source, issuer_id),
            "kind": "tender",
            "reference": issuer_id,
            "listed_reference": reference or None,
            "listed_organisation": row[5].text,
            "url": entry_url,
            **equipment_signals(title, True),
            "listed_published": published,
            "listed_closing": closing,
            "listed_opening": opening,
        })
    limit = WEEK_PAGE_LIMIT if weekly else CLOSING_PAGE_LIMIT
    destination = next_ordinal or ordinal + 1
    return notices, closing_page_link(entry_url, pagination, destination) if destination <= limit else None


class NICTenderAdapter(ListingAdapter):
    def __init__(self, source):
        super().__init__(
            source, (PageSpec("latest-home", 1, PORTALS[source]),), parse_nic_home,
            "nic-public-listings-v3", LATEST_SCOPE,
        )
        self.robots_url = f"https://{urlsplit(PORTALS[source]).netloc}/robots.txt"

    def plan_comprehensive(self) -> list[PageSpec]:
        day = datetime.now(IST).date().isoformat()
        result = [closing_page(self.source, day, 1)]
        if self.source in WEEK_SOURCES:
            result.append(week_page(self.source, day, 1))
        return result

    def accepts_page(self, page: PageSpec | None) -> bool:
        if super().accepts_page(page):
            return True
        if page is None:
            return False
        if match := CLOSING_KEY.fullmatch(page.key):
            return page == closing_page(self.source, match[1], int(match[2]))
        if self.source in WEEK_SOURCES and (match := WEEK_KEY.fullmatch(page.key)):
            return page == week_page(self.source, match[1], int(match[2]))
        return False

    def supports_listing_check(self, page: PageSpec) -> bool:
        """Single read only. Other scopes depend on a distinct form or session pager."""
        today = datetime.now(IST).date().isoformat()
        return ((self.source not in PUBLIC_HOME and page in self.pages)
                or page == closing_page(self.source, today, 1))

    def assisted_organisation(self, page: PageSpec) -> str | None:
        if page in organisation_pages(self.source, PORTALS[self.source]):
            return dict(ORGANISATIONS[self.source])[page.key.removeprefix("organisation:")]
        return None

    def supports_assisted_listing(self, page: PageSpec) -> bool:
        return bool(self.assisted_organisation(page) or self.supports_listing_check(page))

    def parse_assisted_listing(self, page: PageSpec, body: bytes) -> FetchedPage:
        if not self.supports_assisted_listing(page) or not 0 < len(body) <= HTML_LIMIT:
            raise FetchError("UNSUPPORTED_PAGE", "The selected listing is outside its reviewed scope or date.")
        reported_results = None
        try:
            html = body.decode("utf-8")
            if has_captcha(html):
                raise FetchError("CAPTCHA_REQUIRED", "The public listing still requires human verification.")
            organisation = self.assisted_organisation(page)
            if organisation:
                count = re.match(r'<table id="table" data-published-count="([1-9][0-9]?)">', html)
                if not count or int(count[1]) > 50:
                    raise ValueError("The selected organisation count is outside the assisted scope.")
                reported_results = int(count[1])
                notices = parse_organisation_notices(html, page, self.source, organisation, reported_results)
            elif page.key == "latest-home":
                notices = parse_nic_home(html, page)
            else:
                notices, _ = parse_closing(html, self.source, page.key.split(":")[1], 1)
        except ValueError:
            raise FetchError("PARSE_ERROR", "The assisted page did not contain the selected official listing.") from None
        return FetchedPage(
            notices, len(body), sha256(body).hexdigest(), page,
            reported_results=reported_results,
            scope_limit="One manually confirmed public listing. Fingerprint and size cover only the displayed table sample.",
        )

    def fetch(self, page: PageSpec) -> FetchedPage:
        if page in self.pages and self.source in PUBLIC_HOME:
            return fetch_public_home(self.source, page)
        if page in self.pages or not self.accepts_page(page):
            return super().fetch(page)

        week = WEEK_KEY.fullmatch(page.key)
        if week:
            return self.fetch_week(page, week[1], int(week[2]))
        day, ordinal_text = CLOSING_KEY.fullmatch(page.key).groups()
        if day != datetime.now(IST).date().isoformat():
            raise FetchError("LISTING_WINDOW_EXPIRED", "The planned Closing Today date has elapsed.")
        ordinal = int(ordinal_text)
        opener = public_session()
        entry_url = page.url
        body, notices, second_url = self.fetch_closing(entry_url, opener, day, 1)
        if ordinal == 2:
            if second_url is None:
                raise FetchError("PARSE_ERROR", "The portal no longer exposes the planned second page.")
            body, notices, _ = self.fetch_closing(second_url, opener, day, 2, referer=entry_url)
        followups = (closing_page(self.source, day, 2),) if ordinal == 1 and second_url else ()
        scope = (
            f"Public Closing Today on {day} IST, at most {CLOSING_PAGE_LIMIT} pages. "
            "Tenders can repeat across pages. Wider search, documents and amendments require separate review."
        )
        return FetchedPage(notices, len(body), sha256(body).hexdigest(), page, followups, scope_limit=scope)

    def fetch_week(self, page, day, ordinal):
        if day != datetime.now(IST).date().isoformat():
            raise FetchError("LISTING_WINDOW_EXPIRED", "The planned public seven-day closing window has elapsed.")
        opener = public_session()
        endpoint = PORTALS[self.source]
        check_robots(page.url, self.robots_url)
        check_robots(endpoint, self.robots_url)
        landing = public_get(page.url, content_type="text/html", limit=HTML_LIMIT, opener=opener)
        try:
            front = landing.decode("utf-8-sig")
            if has_captcha(front):
                raise FetchError("CAPTCHA_REQUIRED", "The portal explicitly requested a CAPTCHA.")
            fields = close_within_week_fields(front, endpoint)
            body = public_form_post(endpoint, fields, limit=HTML_LIMIT, opener=opener, referer=page.url)
            requests_bytes = len(body)
            html = body.decode("utf-8-sig")
            if has_captcha(html):
                raise FetchError("CAPTCHA_REQUIRED", "The portal explicitly requested a CAPTCHA.")
            notices, follow = parse_closing(html, self.source, day, 1, weekly=True, next_ordinal=max(ordinal, 2))
            if ordinal > 1:
                if not follow:
                    raise FetchError("RESULT_SET_CHANGED", "The portal no longer exposes the planned seven-day page.")
                check_robots(follow, self.robots_url)
                body = public_get(follow, content_type="text/html", limit=HTML_LIMIT, opener=opener, referer=endpoint)
                requests_bytes += len(body)
                html = body.decode("utf-8-sig")
                if has_captcha(html):
                    raise FetchError("CAPTCHA_REQUIRED", "The portal explicitly requested a CAPTCHA.")
                notices, follow = parse_closing(html, self.source, day, ordinal, weekly=True)
        except (ValueError, UnicodeError) as error:
            raise FetchError("PARSE_ERROR", str(error)) from None
        followups = (week_page(self.source, day, ordinal + 1),) if follow else ()
        scope = f"Public bids closing within seven days from {day} IST, up to {WEEK_PAGE_LIMIT} displayed pages."
        return FetchedPage(notices, len(landing) + requests_bytes, sha256(body).hexdigest(), page, followups, scope_limit=scope)

    def fetch_closing(self, url, opener, day, ordinal, *, referer=None):
        check_robots(url, self.robots_url)
        body = public_get(url, content_type="text/html", limit=HTML_LIMIT, opener=opener, referer=referer)
        if has_captcha(body.decode("utf-8", errors="replace")):
            raise FetchError("CAPTCHA_REQUIRED", "The portal explicitly requested a CAPTCHA.")
        try:
            notices, second_url = parse_closing(body.decode("utf-8-sig"), self.source, day, ordinal)
        except ValueError as error:
            raise FetchError("PARSE_ERROR", str(error)) from None
        return body, notices, second_url


class PriorityNICTenderAdapter(NICTenderAdapter):
    def plan_deep(self) -> list[PageSpec]:
        return organisation_pages(self.source, PORTALS[self.source])

    def plan_comprehensive(self) -> list[PageSpec]:
        return super().plan_comprehensive() + self.plan_deep()

    def accepts_page(self, page: PageSpec | None) -> bool:
        return page in self.plan_deep() or super().accepts_page(page)

    def fetch(self, page: PageSpec) -> FetchedPage:
        if page in self.plan_deep():
            return fetch_organisation(page, self.source, PORTALS[self.source], self.robots_url)
        return super().fetch(page)


def parse_nic_home(html: str, page: PageSpec) -> list[dict]:
    notices = []
    for kind, table_id in (("tender", "activeTenders"), ("corrigendum", "activeCorrigendums")):
        rows = table_rows(html, table_id)
        if not 1 <= len(rows) <= 10:
            raise ValueError("A latest-notice sample has an unexpected row count.")
        for row in rows:
            if len(row) != 4 or len(row[0].links) != 1:
                raise ValueError("A latest-notice row has an unexpected layout.")
            title = re.sub(r"^[0-9]+\.\s*", "", row[0].text)
            reference = row[1].text
            closing = listed_datetime(row[2].text)
            opening = listed_datetime(row[3].text)
            if not title or (closing is None and opening is None):
                raise ValueError("A latest-notice row has missing or invalid fields.")
            # Session links can expire and may include request-specific keys.
            # A corrigendum can share the reference and text of other amendments.
            key = stable_hash(kind, reference, title, row[2].text if kind == "corrigendum" or not reference else "")
            notices.append({
                "key": key,
                "kind": kind,
                "reference": reference or None,
                "url": page.url,
                **equipment_signals(title, kind == "tender"),
                "listed_closing": closing,
                "listed_opening": opening,
            })
    return notices


def nic_adapters() -> dict[str, ListingAdapter]:
    return {
        source: PriorityNICTenderAdapter(source) if source in ORGANISATIONS else NICTenderAdapter(source)
        for source in PORTALS
    }
