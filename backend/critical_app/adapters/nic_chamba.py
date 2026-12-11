"""Read the published submission window for the GMC Chamba C-arm tender."""

from datetime import datetime, timezone
from hashlib import sha256
from html.parser import HTMLParser
from http.cookiejar import CookieJar
import re
from urllib.parse import parse_qsl, urljoin, urlsplit
from urllib.request import HTTPCookieProcessor, HTTPSHandler, ProxyHandler, build_opener

from .nic_organisations import ENTRY_QUERY, NOTICE_HEADERS, SEARCH_CAPTCHA_LABEL, _rows, organisation_link
from .nic_tender_fields import TENDER_LABEL, listed_datetime
from .public_http import HTML_LIMIT, TLS_CONTEXT, NoRedirect, check_robots, has_captcha, public_get
from .types import FetchError

PORTAL = "https://hptenders.gov.in/nicgep/app"
SOURCE_URL = f"{PORTAL}?{ENTRY_QUERY}"
ROBOTS_URL = "https://hptenders.gov.in/robots.txt"
REFERENCE = "2026_GMCC_148679_1"
DIRECTORATE = "Directorate of Medical Education and Research"
BUYER_CHAIN = f"{DIRECTORATE}||Pt Jawahar Lal Nehru Government Medical College Chamba||Principal Office"
FIELDS = {
    "Tender ID": "reference",
    "Tender Reference Number": "issuer_reference",
    "Organisation Chain": "buyer_chain",
    "Title": "title",
    "Location": "location",
    "Pincode": "pincode",
    "Published Date": "published_at",
    "Bid Submission Start Date": "opens_at",
    "Bid Submission End Date": "closes_at",
    "Bid Opening Date": "bid_opening_at",
}


class DetailFields(HTMLParser):
    def __init__(self):
        super().__init__()
        self.values = {}
        self.in_details = False
        self.closed = False
        self.label = None
        self.cell = None
        self.parts = []

    def handle_starttag(self, tag, attrs):
        attrs = dict(attrs)
        if tag == "form" and attrs.get("id") == "DisplayTenderDetails":
            if self.in_details or self.closed:
                raise ValueError("The tender detail form is duplicated.")
            self.in_details = True
        elif self.in_details and tag == "tr":
            self.label = None
        elif self.in_details and tag == "td":
            self.cell = attrs.get("class")
            self.parts = []

    def handle_data(self, data):
        if self.in_details and self.cell in {"td_caption", "td_field"}:
            self.parts.append(data)

    def handle_endtag(self, tag):
        if self.in_details and tag == "form":
            self.in_details = False
            self.closed = True
        elif self.in_details and tag == "td":
            value = " ".join("".join(self.parts).split())
            if self.cell == "td_caption":
                self.label = FIELDS.get(value)
            elif self.cell == "td_field" and self.label:
                if self.label in self.values or not value:
                    raise ValueError("A recognized tender field is duplicated or empty.")
                self.values[self.label] = value
                self.label = None
            else:
                self.label = None
            self.cell = None


def parse_chamba_tender_detail(body: bytes) -> dict:
    html = body.decode("utf-8-sig")
    if has_captcha(html):
        raise FetchError("CAPTCHA_REQUIRED", "The HP portal requested a CAPTCHA to view tender details.")
    parser = DetailFields()
    parser.feed(html)
    parser.close()
    values = parser.values
    if not parser.closed or values.get("reference") != REFERENCE or values.get("buyer_chain") != BUYER_CHAIN:
        raise ValueError("The tender detail does not identify the exact GMC Chamba bid.")
    for field in ("published_at", "opens_at", "closes_at", "bid_opening_at"):
        value = listed_datetime(values.get(field, ""))
        if value is None:
            raise ValueError("The portal did not provide exact tender dates and times.")
        values[field] = datetime.fromisoformat(value)
    if not values["published_at"] <= values["opens_at"] < values["closes_at"] <= values["bid_opening_at"]:
        raise ValueError("The portal returned an inconsistent tender chronology.")
    if not values.get("issuer_reference") or not values.get("title"):
        raise ValueError("The portal did not provide the tender title or reference number.")
    return {**values, "source_url": SOURCE_URL, "digest": sha256(body).hexdigest()}


def chamba_detail_link(html: str, count: int) -> tuple[str, str, str, str, str]:
    rows = _rows(html, NOTICE_HEADERS)
    if len(rows) != count or any(len(row) != len(NOTICE_HEADERS) for row in rows):
        raise ValueError("The public directorate results differ from the displayed count or table layout.")
    matches = []
    for row in rows:
        label = TENDER_LABEL.fullmatch(row[4].text)
        if label and label[3] == REFERENCE:
            matches.append((row, label))
    if not matches:
        raise FetchError("TENDER_NOT_LISTED", "The exact Chamba tender is absent from the default directorate listing.")
    if len(matches) != 1:
        raise ValueError("The directorate listing repeated the exact Chamba tender.")
    row, label = matches[0]
    if len(row[4].links) != 1 or row[5].text != BUYER_CHAIN:
        raise ValueError("The listed Chamba row does not match the expected buyer and public detail link.")
    target = urlsplit(urljoin(PORTAL, row[4].links[0]))
    portal = urlsplit(PORTAL)
    fields = parse_qsl(target.query, max_num_fields=5, keep_blank_values=True)
    query = dict(fields)
    if (
        (target.scheme, target.netloc, target.path, target.fragment) != (portal.scheme, portal.netloc, portal.path, "")
        or len(fields) != 5 or set(query) != {"component", "page", "service", "session", "sp"}
        or query["component"] != "$DirectLink" or query["page"] != "FrontEndViewTender"
        or query["service"] != "direct" or query["session"] != "T"
        or not re.fullmatch(r"S[A-Za-z0-9+/=]{1,512}", query["sp"])
    ):
        raise ValueError("The Chamba row does not link to a recognized public tender details page.")
    return target.geturl(), label[1].strip(), label[2].strip(), row[2].text, row[3].text


def fetch_chamba_submission_window() -> dict:
    opener = build_opener(ProxyHandler({}), HTTPSHandler(context=TLS_CONTEXT), NoRedirect(), HTTPCookieProcessor(CookieJar()))
    try:
        check_robots(SOURCE_URL, ROBOTS_URL)
        entry = public_get(SOURCE_URL, content_type="text/html", limit=HTML_LIMIT, opener=opener).decode("utf-8-sig")
        if has_captcha(entry) and SEARCH_CAPTCHA_LABEL not in entry:
            raise FetchError("CAPTCHA_REQUIRED", "The HP portal requested a CAPTCHA for the organisation index.")
        listing = organisation_link(entry, SOURCE_URL, DIRECTORATE)
        if listing is None:
            raise FetchError("TENDER_NOT_LISTED", "The directorate is absent from the public default organisation index.")
        # This follows a published count link without submitting the optional protected search.
        listing_url, count = listing
        check_robots(listing_url, ROBOTS_URL)
        listed = public_get(listing_url, content_type="text/html", limit=HTML_LIMIT, opener=opener, referer=SOURCE_URL)
        html = listed.decode("utf-8-sig")
        if has_captcha(html):
            raise FetchError("CAPTCHA_REQUIRED", "The HP portal requested a CAPTCHA for the directorate results.")
        detail_url, title, issuer_reference, listed_close, listed_opening = chamba_detail_link(html, count)
        check_robots(detail_url, ROBOTS_URL)
        detail = public_get(detail_url, content_type="text/html", limit=HTML_LIMIT, opener=opener, referer=listing_url)
        values = parse_chamba_tender_detail(detail)
        if (
            values["title"] != title or values["issuer_reference"] != issuer_reference
            or values["closes_at"].isoformat() != listed_datetime(listed_close)
            or values["bid_opening_at"].isoformat() != listed_datetime(listed_opening)
        ):
            raise FetchError("CONFLICTING_EVIDENCE", "The directory listing and tender detail disagree.")
    except ValueError as error:
        raise FetchError("PARSE_ERROR", str(error)) from None
    return {**values, "observed_at": datetime.now(timezone.utc)}
