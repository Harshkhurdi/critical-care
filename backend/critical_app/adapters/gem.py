"""Public GeM All Bids and Advanced Search forms."""

from dataclasses import dataclass
from datetime import date, datetime, timedelta, timezone
from hashlib import sha256
from html import unescape
from html.parser import HTMLParser
from http.client import HTTPException
from http.cookiejar import CookieJar
import json
import logging
import os
import re
import ssl
from time import monotonic
from urllib.error import HTTPError, URLError
from urllib.parse import urlencode
from urllib.request import HTTPCookieProcessor, HTTPSHandler, ProxyHandler, Request, build_opener
from zoneinfo import ZoneInfo

from critical_app.processing_metrics import measure

from . import public_http
from .institutional_candidates import is_medical_package
from .jk_chd_buyers import REGIONAL_BUYERS as JK_CHD_BUYERS
from .listings import ListingAdapter, matches_for, stable_hash
from .public_http import (
    HTML_LIMIT, RESPONSE_TIMEOUT, SOCKET_TIMEOUT, USER_AGENT, NoRedirect, publisher_restriction,
    check_robots, error_type_name, has_captcha, read_body, retry_after, safe_target,
)
from .types import FetchedPage, FetchError, PageSpec

log = logging.getLogger(__name__)

ORIGIN = "https://bidplus.gem.gov.in"
LISTING = f"{ORIGIN}/all-bids"
SEARCH = f"{ORIGIN}/all-bids-data"
ADVANCED = f"{ORIGIN}/advance-search"
ADVANCED_SEARCH = f"{ORIGIN}/search-bids"
BOQ_OPTIONS = f"{ORIGIN}/boq-title-adv"
ROBOTS = f"{ORIGIN}/robots.txt"
PAGE_SIZE = 10
CSRF_FIELD = "csrf_bd_gem_nk"
SEARCH_TERMS = {
    "gem-ventilators": "ventilator",
    "gem-defibrillators": "defibrillator",
    "gem-patient-monitors": "patient monitor",
    # The public search returned HTTP 404 with the hyphenated spelling.
    "gem-c-arm": "C Arm",
    "gem-infusion-pumps": "syringe infusion pump",
}
DEEP_SEARCH_TERMS = {
    **SEARCH_TERMS,
    "gem-icu-ventilators": "ICU ventilator",
    "gem-biphasic-defibrillators": "biphasic defibrillator",
    "gem-multipara-monitors": "multipara monitor",
    "gem-mobile-c-arm": "mobile C Arm",
    "gem-volumetric-pumps": "volumetric infusion pump",
    "gem-syringe-pumps": "syringe pump",
    "gem-hospital-equipment": "hospital equipment",
    "gem-medical-equipment-boq": "medical equipment BOQ",
    "gem-aed": "AED",
    "gem-multiparameter-monitor": "multiparameter monitor",
    "gem-bedside-monitor": "bedside monitor",
    "gem-icu-monitor": "ICU monitor",
    "gem-vital-signs-monitor": "vital signs monitor",
    "gem-icu-equipment": "ICU equipment",
    "gem-hfnc": "HFNC",
    "gem-high-flow-nasal-cannula": "high flow nasal cannula",
    "gem-bipap": "BiPAP",
    "gem-cpap": "CPAP",
    "gem-neonatal-ventilator": "neonatal ventilator",
    "gem-transport-ventilator": "transport ventilator",
    "gem-portable-ventilator": "portable ventilator",
    "gem-fluoroscopy": "fluoroscopy",
    "gem-image-intensifier": "image intensifier",
    "gem-telemetry-monitor": "telemetry monitor",
    "gem-modular-monitor": "modular monitor",
    "gem-central-monitor": "central monitor",
    "gem-central-monitoring-system": "central monitoring system",
    "gem-pca-pump": "PCA pump",
    "gem-patient-controlled-analgesia": "patient controlled analgesia pump",
}
DEFAULT_DEEP_CAP = 8
MAX_DEEP_CAP = 20
SCOPE = (
    "GeM Quick checks nationwide equipment keywords. Regional discovery pages through dated public category, "
    "medical buyer and consignee city searches. A matching search alone does not verify delivery or legal status."
)
HEALTH_MINISTRY = "Ministry of Health and Family Welfare"
REGIONAL_GEM_STATES = {
    "punjab": "PUNJAB", "chandigarh": "CHANDIGARH", "himachal-pradesh": "HIMACHAL PRADESH",
    "jammu-and-kashmir": "JAMMU & KASHMIR", "haryana": "HARYANA", "uttarakhand": "UTTARAKHAND",
}
REGIONS_BY_GEM_STATE = {state: region for region, state in REGIONAL_GEM_STATES.items()}
ESIC_MINISTRY = "Ministry of Labour and Employment"
ESIC_REGIONS = ("punjab", "chandigarh", "haryana")
ESIC_INSTITUTIONS = "ESIC branches in Punjab, Chandigarh and Haryana, including Ludhiana and Faridabad"

EQUIPMENT_SCOPES = {
    "icu-ventilators-v2": "ICU ventilators",
    "syringe-pumps": "Syringe pumps",
    "volumetric-pumps": "Volumetric infusion pumps",
    "defibrillators": "Defibrillators",
    "aed": "Automated external defibrillators",
    "multipara-high-end": "High-end multiparameter monitors",
    "multipara-low-end": "Multiparameter monitors",
    "patient-monitors": "Patient monitors",
    "c-arm-v2": "C-arm systems",
    "mobile-c-arm": "Mobile C-arm systems",
    "boq-defibrillator": "Defibrillators",
    "boq-aed-hs1": "Philips Heart Start HS1 automated external defibrillators",
    "cardiac-monitor-with-defibrillator": "Cardiac monitors with defibrillators",
    "defibrillator-cpr-pacing": "Defibrillators with CPR and pacing",
    "multipara-high-end-v2": "High-end multiparameter monitors",
    "multipara-high-end-legacy": "High-end multiparameter monitors",
    "multipara-low-end-legacy": "Multiparameter monitors",
    "central-monitoring-station": "Central patient monitoring stations",
}


@dataclass(frozen=True)
class RegionalQuery:
    key: str
    form: str
    value: str
    parent: str = ""
    # Fixed adjacent closing windows, measured in days from the run's IST start date.
    windows: tuple[int, ...] = (30,)
    reviewed_regions: tuple[str, ...] = ()
    institution_context: str | None = None

    @property
    def applicable_regions(self) -> tuple[str, ...]:
        if self.form in {"buyer-state", "consignee"}:
            return (REGIONS_BY_GEM_STATE[self.parent],)
        return self.reviewed_regions

    def preview(self):
        if self.form in {"ministry", "buyer-state"}:
            limit = "Exact GeM buyer option. Returns all listed goods and services from that buyer search. The buyer does not establish delivery."
        elif self.form == "consignee":
            limit = "State and city search only. It does not specify an institution, an equipment line, or a contractual destination."
        else:
            limit = "Nationwide equipment discovery. Inspect the original for contractual delivery and equipment scope."
        return {
            "key": self.key,
            "form": self.form,
            "applicable_regions": self.applicable_regions,
            "institution": self.institution_context or (self.value if self.form in {"ministry", "buyer-state"} else None),
            "parent_organization": self.parent if self.form == "ministry" else None,
            "buyer_scope": self.value if self.form in {"ministry", "buyer-state"} else None,
            "buyer_state": self.parent if self.form == "buyer-state" else None,
            "consignee_scope": f"{self.parent} / {self.value}" if self.form == "consignee" else None,
            "equipment_scope": EQUIPMENT_SCOPES.get(self.key, "All tracked equipment families screened from results"),
            "publication_route": ADVANCED,
            "search_limitations": limit,
            "exact_value": self.value,
        }


# Append new entries to preserve the checkpoint numbering of existing runs.
# Values are the category options and exact ministry, organization and consignee
# choices offered by the public Advanced Search form, including significant case/space.
CONSIGNEE_WINDOWS = (3, 4, 7, 7, 9)
REGIONAL_QUERIES = (
    RegionalQuery("icu-ventilators-v2", "category", "home_medi_resp_posi_ic30503835"),
    RegionalQuery("pgimer-chandigarh", "ministry", "Post Graduate Institute of Medical Education and Research Chandigarh", HEALTH_MINISTRY,
                  reviewed_regions=("punjab", "chandigarh"), institution_context="PGIMER Chandigarh and its Sangrur satellite"),
    RegionalQuery("samba", "consignee", "Samba", "JAMMU & KASHMIR", CONSIGNEE_WINDOWS),
    RegionalQuery("punjab-health-systems", "buyer-state", "PUNJAB HEALTH SYSTEMS CORPORATION", "PUNJAB"),
    RegionalQuery("gmch-chandigarh", "buyer-state", "Government Medical College and Hospital", "CHANDIGARH"),
    RegionalQuery("gmc-nahan", "buyer-state", "Dr YASHWANT SINGH PARMAR MEDICAL COLLEGE NAHAN", "HIMACHAL PRADESH"),
    RegionalQuery("jk-medical-supplies", "buyer-state", "JK Medical Supplies Corporation", "JAMMU & KASHMIR"),
    RegionalQuery("haryana-medical-education", "buyer-state", "Directorate of Medical Education & Research", "HARYANA"),
    RegionalQuery("uttarakhand-health", "buyer-state", "Uttarakhand Health and Family Welfare Society Dehradun ", "UTTARAKHAND"),
    RegionalQuery("aiims", "ministry", "All India Institute of Medical Sciences (AIIMS)", HEALTH_MINISTRY, (3, 4)),
    RegionalQuery("syringe-pumps", "category", "home_medi_intr_in70778182_syri"),
    RegionalQuery("volumetric-pumps", "category", "home_medi_intr_in70778182_volu"),
    RegionalQuery("defibrillators", "category", "home_me11112750_pa13066875_elec_defi"),
    RegionalQuery("aed", "category", "home_medi_emer_mobi_auto"),
    RegionalQuery("multipara-high-end", "category", "home_medi_pa46613086_acut_hi06331207"),
    RegionalQuery("multipara-low-end", "category", "home_medi_pa46613086_acut_mu05214533"),
    RegionalQuery("patient-monitors", "category", "home_medi_pa46613086_acut_acut"),
    RegionalQuery("c-arm-v2", "category", "home_medi_me82145311_me36660418_carm"),
    RegionalQuery("mobile-c-arm", "category", "home_medi_me82145311_me36660418_mobi"),
    RegionalQuery("bathinda", "consignee", "BATHINDA", "PUNJAB", CONSIGNEE_WINDOWS),
    RegionalQuery("chandigarh", "consignee", "CHANDIGARH", "CHANDIGARH", CONSIGNEE_WINDOWS),
    RegionalQuery("bilaspur", "consignee", "BILASPUR", "HIMACHAL PRADESH", CONSIGNEE_WINDOWS),
    RegionalQuery("jhajjar", "consignee", "JHAJJAR", "HARYANA", CONSIGNEE_WINDOWS),
    RegionalQuery("dehradun", "consignee", "DEHRADUN", "UTTARAKHAND", CONSIGNEE_WINDOWS),
    RegionalQuery("boq-defibrillator", "boq", "Defibrillator"),
    RegionalQuery("boq-aed-hs1", "boq", "Philips Heart Start HS1 AED"),
    RegionalQuery("boq-medical-equipment", "boq", "MEDICAL EQUIPMENT"),
    RegionalQuery("cardiac-monitor-with-defibrillator", "category", "home_medi_emer_mobi_card"),
    RegionalQuery("defibrillator-cpr-pacing", "category", "home_medi_emer_mobi_de38262287"),
    RegionalQuery("multipara-high-end-v2", "category", "home_medi_pa46613086_acut_hi35377526"),
    RegionalQuery("multipara-high-end-legacy", "category", "home_medi_pa46613086_acut_hi27020520"),
    RegionalQuery("multipara-low-end-legacy", "category", "home_medi_pa46613086_acut_mult"),
    RegionalQuery("central-monitoring-station", "category", "home_medi_pa46613086_acut_ce66633281"),
    RegionalQuery("almora", "consignee", "ALMORA", "UTTARAKHAND", CONSIGNEE_WINDOWS),
    RegionalQuery("nainital", "consignee", "NAINITAL", "UTTARAKHAND", CONSIGNEE_WINDOWS),
    RegionalQuery("aims-mohali", "buyer-state", "Dr B R Ambedkar State Institute of Medical Science", "PUNJAB"),
    RegionalQuery("bfuhs", "buyer-state", "Baba Farid University of Health Sciences Faridkot", "PUNJAB"),
    RegionalQuery("gmc-amritsar", "buyer-state", "Government Medical College Amritsar", "PUNJAB"),
    RegionalQuery("hll-lifecare", "ministry", "HLL Lifecare Limited", HEALTH_MINISTRY),
    RegionalQuery("hites", "ministry", "HLL INFRA TECH SERVICES Limited", HEALTH_MINISTRY),
    RegionalQuery("icmr", "ministry", "Indian Council of Medical Research (ICMR)", HEALTH_MINISTRY),
    RegionalQuery("tata-memorial-centre", "ministry", "Tata Memorial Centre", "Department of Atomic Energy",
                  reviewed_regions=("punjab",), institution_context="Tata Memorial Centre and its Mullanpur and Sangrur units"),
    RegionalQuery("esic", "ministry", "Employees State Insurance Corporation", ESIC_MINISTRY,
                  reviewed_regions=ESIC_REGIONS, institution_context=ESIC_INSTITUTIONS),
    RegionalQuery("esic-alternate", "ministry", "Employees State Insurance Corporation (ESIC)", ESIC_MINISTRY,
                  reviewed_regions=ESIC_REGIONS, institution_context=ESIC_INSTITUTIONS),
    RegionalQuery("bbmb", "ministry", "BHAKRA BEAS MANAGEMENT BOARD", "Ministry of Power",
                  reviewed_regions=("punjab",), institution_context="Bhakra Beas Management Board, including BBMB Hospital Nangal"),
    RegionalQuery("gmc-jammu-and-associated-hospitals", "buyer-state", "Government Medical College and Associated Hospitals ", "JAMMU & KASHMIR"),
    RegionalQuery("skims", "buyer-state", "Sher-i-Kashmir Institute of Medical Sciences Srinagar", "JAMMU & KASHMIR"),
    RegionalQuery("mohali", "consignee", "Mohali", "PUNJAB", CONSIGNEE_WINDOWS),
    RegionalQuery("sas-nagar", "consignee", "S.A.S NAGAR", "PUNJAB", CONSIGNEE_WINDOWS),
    RegionalQuery("sangrur", "consignee", "SANGRUR", "PUNJAB", CONSIGNEE_WINDOWS),
    RegionalQuery("patiala", "consignee", "PATIALA", "PUNJAB", CONSIGNEE_WINDOWS),
    RegionalQuery("amritsar", "consignee", "AMRITSAR", "PUNJAB", CONSIGNEE_WINDOWS),
    RegionalQuery("ludhiana", "consignee", "LUDHIANA", "PUNJAB", CONSIGNEE_WINDOWS),
    RegionalQuery("faridkot", "consignee", "FARIDKOT", "PUNJAB", CONSIGNEE_WINDOWS),
    RegionalQuery("rupnagar", "consignee", "RUPNAGAR", "PUNJAB", CONSIGNEE_WINDOWS),
    RegionalQuery("jalandhar", "consignee", "JALANDHAR", "PUNJAB", CONSIGNEE_WINDOWS),
    RegionalQuery("firozpur", "consignee", "FIROZPUR", "PUNJAB", CONSIGNEE_WINDOWS),
    RegionalQuery("ferozepur", "consignee", "FEROZEPUR", "PUNJAB", CONSIGNEE_WINDOWS),
    RegionalQuery("faridabad", "consignee", "FARIDABAD", "HARYANA", CONSIGNEE_WINDOWS),
    RegionalQuery("rohtak", "consignee", "ROHTAK", "HARYANA", CONSIGNEE_WINDOWS),
    RegionalQuery("jammu", "consignee", "JAMMU", "JAMMU & KASHMIR", CONSIGNEE_WINDOWS),
    RegionalQuery("srinagar-jk", "consignee", "SRINAGAR", "JAMMU & KASHMIR", CONSIGNEE_WINDOWS),
    RegionalQuery("kangra", "consignee", "KANGRA", "HIMACHAL PRADESH", CONSIGNEE_WINDOWS),
    RegionalQuery("shimla", "consignee", "SHIMLA", "HIMACHAL PRADESH", CONSIGNEE_WINDOWS),
    RegionalQuery("pauri-garhwal", "consignee", "Pauri Garhwal", "UTTARAKHAND", CONSIGNEE_WINDOWS),
    *(RegionalQuery(*entry) for entry in JK_CHD_BUYERS),
    RegionalQuery("udham-singh-nagar", "consignee", "UDHAM SINGH NAGAR", "UTTARAKHAND", CONSIGNEE_WINDOWS),
    RegionalQuery("udam-singh-nagar", "consignee", "Udam Singh Nagar", "UTTARAKHAND", CONSIGNEE_WINDOWS),
    *(RegionalQuery(district.lower(), "consignee", district, "HIMACHAL PRADESH", CONSIGNEE_WINDOWS)
      for district in ("CHAMBA", "HAMIRPUR", "MANDI", "KULLU", "SIRMAUR")),
)
REGIONAL_BY_KEY = {query.key: (index, query) for index, query in enumerate(REGIONAL_QUERIES, 1)}
BID_NUMBER = re.compile(r"GEM/[0-9]{4}/[BR]/[0-9]{1,18}")
MEDICAL_BUNDLE = re.compile(
    r"\b(?:intensive care(?: unit)?|ICU|critical[ -]care)\s+(?:medical\s+)?(?:equipments?|packages?|BOQ)\b"
    r"|\b(?:hospital|medical)\s+equipments?\s+(?:packages?|bundles?|BOQ)\b"
    r"|\b(?:supply|procurement|purchase)\s+(?:and installation\s+)?of\s+(?:various\s+)?"
    r"(?:medical|hospital|radiology|operating theat(?:re|er)|emergency)\s+equipments?\b"
    r"|\bBOQ\b.{0,40}\b(?:medical|hospital|ICU|critical[ -]care)\s+equipments?\b"
    r"|^(?:medical|hospital)\s+equipments?(?: items)?\.?$",
    re.IGNORECASE,
)


class SearchControls(HTMLParser):
    def __init__(self):
        super().__init__()
        self.has_keyword = False
        self.has_submit = False
        self.has_ongoing = False
        self.fields = {}

    def handle_starttag(self, tag, attrs):
        attributes = dict(attrs)
        control = attributes.get("id")
        if tag == "input" and control == "searchBid" and attributes.get("type") == "search":
            self.has_keyword = True
        if control == "searchBidRA" and tag in {"a", "button", "input"}:
            self.has_submit = True
        if tag == "input" and control == "ongoing_bids" and attributes.get("type") == "checkbox":
            self.has_ongoing = True
        if tag == "input" and attributes.get("type") == "hidden" and control in {"cname", "chash"}:
            self.fields[control] = attributes.get("value")


def search_token(html: str) -> str:
    if has_captcha(html):
        raise FetchError("CAPTCHA_REQUIRED", "GeM explicitly requested a CAPTCHA.")
    controls = SearchControls()
    controls.feed(html)
    default_filter = re.search(r"window\.filter\[['\"]bidStatusType['\"]\]\s*=\s*['\"]ongoing_bids['\"]", html)
    if not (controls.has_keyword and controls.has_submit and controls.has_ongoing and default_filter):
        raise FetchError("PARSE_ERROR", "GeM no longer exposes the verified ongoing-bid search controls.")
    token = controls.fields.get("chash")
    if controls.fields.get("cname") != CSRF_FIELD or not isinstance(token, str) or not re.fullmatch(r"[0-9a-f]{32}", token):
        raise FetchError("PARSE_ERROR", "GeM no longer exposes the verified public search session field.")
    if SEARCH not in html or not re.search(r"['\"]" + re.escape(CSRF_FIELD) + r"['\"]\s*:\s*['\"]" + token + r"['\"]", html):
        raise FetchError("PARSE_ERROR", "GeM no longer matches the verified public search submission.")
    return token


def check_search_controls(html, mode):
    controls = SearchControls()
    controls.feed(html)
    expected = ("searchType('exact')", "window.param['searchType'] = type",
                "window.param['searchBid'] = searchparam", f"bidStatusTypeFilter('{mode}')",
                "postdata['param'] = window.param", "postdata['filter'] = window.filter")
    if not controls.has_submit or not all(part in html for part in expected):
        raise FetchError("PARSE_ERROR", "GeM changed its public exact search or status filter.")


RETRYABLE_POST_PREFIXES = (
    f"{ORIGIN}/public-bid-other-details/",
    f"{ORIGIN}/bidding/bid/viewCorrigendum/",
)


@measure("source_request")
def request_body(opener, request: Request, allowed_types: set[str], *, empty_404=None,
                 deadline=None, refresh_search=None) -> bytes:
    method = request.get_method()
    # These POST routes are reviewed read-only public lookups. Other POST routes
    # get one attempt, even when their request bytes could be sent again.
    retryable_post = (
        method == "POST"
        and isinstance(request.data, bytes)
        and (request.full_url == SEARCH or request.full_url.startswith(RETRYABLE_POST_PREFIXES))
    )
    delays = ()
    if retryable_post and refresh_search is not None:
        delays = public_http.GEM_DISCONNECT_BACKOFF
    elif method == "GET" and deadline is None:
        delays = public_http.DISCONNECT_BACKOFF
    if retryable_post:
        request.add_header("Connection", "close")
    if deadline is None:
        deadline = monotonic() + RESPONSE_TIMEOUT
    for attempt in range(len(delays) + 1):
        remaining = deadline - monotonic()
        if remaining <= 0:
            break
        response_started = False
        try:
            with opener.open(request, timeout=min(SOCKET_TIMEOUT, remaining)) as response:
                response_started = True
                delay = retry_after(response.headers.get("Retry-After"))
                restriction = publisher_restriction(response, HTML_LIMIT, deadline, response.status, delay)
                if restriction:
                    raise restriction
                if response.status != 200 or response.headers.get_content_type() not in allowed_types:
                    raise FetchError("UNEXPECTED_RESPONSE", "GeM returned an unexpected response type.", http_status=response.status)
                return read_body(response, HTML_LIMIT, deadline)
        except HTTPError as response:
            with response:
                status = response.code
                delay = retry_after(response.headers.get("Retry-After"))
                restriction = publisher_restriction(response, HTML_LIMIT, deadline, status, delay)
                if restriction:
                    raise restriction from None
                if status == 429 or (status >= 400 and delay is not None):
                    raise FetchError("RATE_LIMITED", "GeM requested a pause.", http_status=status, retry_after_seconds=delay) from None
                if status == 404 and request.get_method() == "POST" and (
                    request.full_url == ADVANCED_SEARCH or empty_404
                ):
                    body = read_body(response, HTML_LIMIT, deadline)
                    if (empty_404 or is_empty_advanced_result)(body):
                        return body
                if 300 <= status < 400:
                    raise FetchError("REDIRECT_DISALLOWED", "GeM redirected the verified search.", http_status=status,
                                     retry_after_seconds=delay) from None
                raise FetchError("HTTP_ERROR", "GeM returned an HTTP error.", http_status=status, retry_after_seconds=delay) from None
        except (URLError, OSError, HTTPException) as error:
            if ((not retryable_post or not response_started)
                    and public_http.wait_for_disconnect_retry(error, attempt, delays, deadline, jitter=retryable_post)):
                if retryable_post:
                    opener, request = refresh_search(deadline)
                    request.add_header("Connection", "close")
                continue
            if isinstance(error, ssl.SSLCertVerificationError) or isinstance(
                getattr(error, "reason", None), ssl.SSLCertVerificationError
            ):
                raise FetchError("TLS_VERIFICATION_FAILED", "The system did not trust the GeM TLS certificate.") from None
            if isinstance(error, TimeoutError) or isinstance(getattr(error, "reason", None), TimeoutError):
                raise FetchError("TIMEOUT", "GeM exceeded the request time limit.") from None
            log.warning("GeM connection failed for %s (%s).", safe_target(request.full_url), error_type_name(error))
            raise FetchError("NETWORK_ERROR", "The GeM connection failed.") from None
    raise FetchError("TIMEOUT", "GeM exceeded the request time limit.")


def anonymous_form(url, *, deadline=None):
    opener = build_opener(ProxyHandler({}), HTTPSHandler(context=public_http.tls_context_for(url)), NoRedirect(),
                          HTTPCookieProcessor(CookieJar()))
    headers = {"User-Agent": USER_AGENT, "Accept-Encoding": "identity"}
    request = Request(url, headers={**headers, "Accept": "text/html"})
    limits = {} if deadline is None else {"deadline": deadline}
    body = request_body(opener, request, {"text/html"}, **limits)
    try:
        html = body.decode("utf-8-sig")
    except UnicodeError:
        raise FetchError("PARSE_ERROR", "GeM returned an unreadable public search form.") from None
    if has_captcha(html):
        raise FetchError("CAPTCHA_REQUIRED", "GeM explicitly requested a CAPTCHA.")
    return opener, headers, html


@dataclass
class _PublicSearchSession:
    form: tuple

    def __iter__(self):
        return iter(self.form)

    def __getitem__(self, index):
        return self.form[index]


def public_search_session(*, deadline=None):
    limits = {} if deadline is None else {"deadline": deadline}
    opener, headers, html = anonymous_form(LISTING, **limits)
    return _PublicSearchSession((opener, headers, html, search_token(html)))


def is_empty_advanced_result(body):
    try:
        reply = json.loads(body)
    except (UnicodeError, ValueError, RecursionError):
        return False
    return (isinstance(reply, dict) and type(reply.get("status")) is int and reply["status"] == 0
            and reply.get("code") == 404 and reply.get("message") == "No data found")


def advanced_payload(query, start, end, ordinal):
    if query.form == "category":
        return {"searchType": "bidNumber", "bidNumber": "", "category": query.value,
                "bidEndFrom": start, "bidEndTo": end, "page": ordinal}
    if query.form == "consignee":
        return {"searchType": "con", "state_name_con": query.parent, "city_name_con": query.value,
                "bidEndFromCon": start, "bidEndToCon": end, "page": ordinal}
    if query.form == "boq":
        return {"searchType": "boq", "boqtitle_con": query.value, "bidvalue": "",
                "bidEndFromBoq": start, "bidEndToBoq": end, "page": ordinal}
    return {"searchType": "ministry-search", "ministry": query.parent if query.form == "ministry" else "",
            "buyerState": query.parent if query.form == "buyer-state" else "", "organization": query.value,
            "department": "", "bidEndFromMin": start, "bidEndToMin": end, "page": ordinal}


def advanced_token(html, query, payload):
    fields = set(re.findall(r"""payload\[['"](\w+)['"]\]\s*=\s*document\.getElementById\(""", html))
    matches = set(re.findall(r"""['"]""" + CSRF_FIELD + r"""['"]\s*:\s*['"]([0-9a-f]{32})['"]""", html))
    if (not set(payload).difference({"searchType", "page"}) <= fields or len(matches) != 1
            or f"searchBid('{payload['searchType']}')" not in html or ADVANCED_SEARCH not in html
            or "dateFormat: 'yy-mm-dd'" not in html or "payload['page'] = window.currentPage" not in html
            or not re.search(r"onPageClick\s*:\s*function\s*\(pageNumber\)\s*\{\s*window\.currentPage\s*=\s*pageNumber;\s*loadBids\(payload\)", html)):
        raise FetchError("PARSE_ERROR", "GeM changed the reviewed public advanced search form or pagination.")
    if query.form == "category":
        category = re.search(r'<select\b[^>]*\bid="categorybid"[^>]*>(.*?)</select>', html, re.DOTALL)
        if not category or f'<option value="{query.value}"' not in category.group(1):
            raise FetchError("PARSE_ERROR", "GeM no longer offers the planned equipment category.")
    elif query.form == "consignee":
        if not all(f"{ORIGIN}/{path}" in html for path in ("state-list-adv", "city-list-adv")):
            raise FetchError("PARSE_ERROR", "GeM changed the public consignee location controls.")
    elif query.form == "boq":
        if BOQ_OPTIONS not in html or 'id="boqtitle_con"' not in html:
            raise FetchError("PARSE_ERROR", "GeM changed the public BOQ title controls.")
    elif not all(f"{ORIGIN}/{path}" in html for path in ("ministry-list-adv", "org-list-adv")):
        raise FetchError("PARSE_ERROR", "GeM changed the public ministry and organization controls.")
    return matches.pop()


def submit_advanced(query, start, end, ordinal):
    check_robots(ADVANCED, ROBOTS)
    check_robots(ADVANCED_SEARCH, ROBOTS)
    opener, headers, html = anonymous_form(ADVANCED)
    payload = advanced_payload(query, start.isoformat(), end.isoformat(), ordinal)
    token = advanced_token(html, query, payload)
    return post_search(opener, headers, token, ADVANCED, ADVANCED_SEARCH, payload)


def _validate_ongoing_form(html, page_number, require_end_clock, exact):
    if exact:
        check_search_controls(html, "ongoing_bids")
    if page_number is not None and not (
        re.search(r"postdata\[['\"]page['\"]\]\s*=\s*page\b", html)
        and re.search(r"onPageClick\s*:\s*function\s*\(pageNumber\)\s*\{[^}]*\bloadBids\(pageNumber\)", html)
    ):
        raise FetchError("PARSE_ERROR", "GeM no longer exposes the verified result page controls.")
    if require_end_clock and not (
        re.search(r"end_date_js\s*=\s*new Date\(bidData\.final_end_date_sort\)", html)
        and re.search(r"end_date_js\.getUTCDate\(\).*?end_date_js\.getUTCMonth\(\).*?end_date_js\.getUTCFullYear\(\)", html)
        and re.search(r"end_date_js\.toLocaleTimeString\([^\n]*timeZone:\s*['\"]UTC['\"]", html)
    ):
        raise FetchError("PARSE_ERROR", "GeM's public closing-time display no longer matches the reviewed format.")


def submit_search(keyword: str, page_number: int | None = None, *, require_end_clock: bool = False,
                  exact: bool = False, session=None) -> bytes:
    payload = {
        "param": {"searchBid": keyword, "searchType": "exact" if exact else "fullText"},
        "filter": {
            "bidStatusType": "ongoing_bids",
            "byType": "all",
            "highBidValue": "",
            "byEndDate": {"from": "", "to": ""},
            "sort": "Bid-End-Date-Oldest",
        },
    }
    if page_number is not None and page_number > 1:
        payload["page"] = page_number
    def validate_form(html):
        _validate_ongoing_form(html, page_number, require_end_clock, exact)

    session = session if session is not None else public_search_session()
    return submit_public_search(session, payload, validate_form)


def submit_public_search(session, payload, validate_form, *, empty_404=None):
    opener, headers, html, token = session
    validate_form(html)

    def refresh_search(deadline):
        fresh_session = public_search_session(deadline=deadline)
        new_opener, new_headers, new_html, new_token = fresh_session
        validate_form(new_html)
        # Status and corrigendum work can reuse the newly verified form and cookies.
        session.form = fresh_session.form
        return new_opener, _search_request(new_headers, new_token, LISTING, SEARCH, payload)

    options = {}
    if isinstance(session, _PublicSearchSession):
        options["refresh_search"] = refresh_search
    if empty_404 is not None:
        options["empty_404"] = empty_404
    return post_search(opener, headers, token, LISTING, SEARCH, payload, **options)


def _search_request(headers, token, form, endpoint, payload):
    return Request(endpoint, data=urlencode({"payload": json.dumps(payload), CSRF_FIELD: token}).encode(), headers={
        **headers,
        "Accept": "application/json, text/html",
        "Content-Type": "application/x-www-form-urlencoded; charset=UTF-8",
        "Origin": ORIGIN,
        "Referer": form,
        "X-Requested-With": "XMLHttpRequest",
    })


def post_search(opener, headers, token, form, endpoint, payload, **options):
    request = _search_request(headers, token, form, endpoint, payload)
    return request_body(opener, request, {"application/json", "text/html"}, **options)


def first_value(row: dict, name: str):
    value = row.get(name)
    if isinstance(value, list):
        return value[0] if value else None
    return value


def decimal(value) -> str:
    if type(value) is int:
        value = str(value)
    if isinstance(value, str) and re.fullmatch(r"[1-9][0-9]{0,17}", value):
        return value
    raise ValueError("Invalid GeM numeric identifier.")


def listed_date(value) -> tuple[str | None, str | None]:
    if value is None:
        return None, None
    if not isinstance(value, str) or not re.fullmatch(
        r"[0-9]{4}-[0-9]{2}-[0-9]{2}T[0-9]{2}:[0-9]{2}:[0-9]{2}(?:\.[0-9]{1,9})?(?:Z|[+-][0-9]{2}:[0-9]{2})", value,
    ):
        raise ValueError("Invalid GeM date.")
    date = datetime.fromisoformat(value)
    # The listing displays the calendar date of this timestamp in UTC.
    return date.astimezone(timezone.utc).date().isoformat(), value


@measure("listing_parsing")
def parse_result_page(body: str, page_number: int, *, include_portal_identity=False, document_link=None) -> tuple[list[dict], int]:
    envelope = json.loads(body)
    if not isinstance(envelope, dict) or type(envelope.get("status")) is not int or envelope["status"] != 1:
        raise ValueError("Unsuccessful GeM envelope.")
    if type(envelope.get("code")) is not int or envelope["code"] != 200:
        raise ValueError("Unsuccessful GeM search.")
    results = envelope.get("response")
    results = results.get("response") if isinstance(results, dict) else None
    if not isinstance(results, dict):
        raise ValueError("Missing GeM search results.")
    total, offset, rows = results.get("numFound"), results.get("start"), results.get("docs")
    if type(total) is not int or total < 0 or type(offset) is not int or offset != (page_number - 1) * PAGE_SIZE:
        raise ValueError("Invalid GeM page counts or offset.")
    if not isinstance(rows, list) or len(rows) != min(max(total - offset, 0), PAGE_SIZE):
        raise ValueError("Incomplete GeM result page.")

    notices = []
    for row in rows:
        if not isinstance(row, dict):
            raise ValueError("Invalid GeM search row.")
        reference = first_value(row, "b_bid_number")
        if not isinstance(reference, str) or not BID_NUMBER.fullmatch(reference):
            raise ValueError("Invalid GeM bid number.")
        # The status lookup must never confirm a bid the public card labels cancelled.
        if include_portal_identity and str(first_value(row, "b_status")) in {"3", "5"}:
            continue
        identifier = decimal(first_value(row, "b_id"))
        bid_type = decimal(first_value(row, "b_bid_type"))
        if bid_type == "5":
            document = "showdirectradocumentPdf"
        elif bid_type == "2":
            evaluation = first_value(row, "b_eval_type")
            if type(evaluation) is int:
                evaluation = str(evaluation)
            if not isinstance(evaluation, str) or not re.fullmatch(r"[0-9]{1,6}", evaluation):
                raise ValueError("Invalid GeM auction evaluation type.")
            document = "list-ra-schedules" if int(evaluation) > 0 else "showradocumentPdf"
        else:
            document = "showbidDocument"
        category = first_value(row, "b_category_name")
        title = first_value(row, "bbt_title")
        if not isinstance(category, str) or (title is not None and not isinstance(title, str)):
            raise ValueError("Invalid GeM listed equipment text.")
        visible_fields = [" ".join(unescape(value).split()) for value in (category, title or "")]
        visible_text = " ".join(visible_fields)
        categories = matches_for(visible_text)
        start_date, start_timestamp = listed_date(first_value(row, "final_start_date_sort"))
        end_date, end_timestamp = listed_date(first_value(row, "final_end_date_sort"))
        notice = {
            "key": stable_hash("gem-bid", reference),
            "reference": reference,
            "url": document_link(row, document, identifier) if document_link else f"{ORIGIN}/{document}/{identifier}",
            "categories": categories,
            "listed_start_date": start_date,
            "listed_end_date": end_date,
            "source_start_timestamp": start_timestamp,
            "source_end_timestamp": end_timestamp,
        }
        if include_portal_identity:
            notice.update(gem_bid_id=identifier, gem_bid_type=bid_type)
        if not categories and any(MEDICAL_BUNDLE.search(field) or is_medical_package(field) for field in visible_fields):
            notice["potential_medical"] = True
        notices.append(notice)
    return notices, total


def parse_listing(body: str) -> list[dict]:
    notices, _ = parse_result_page(body, 1)
    return notices


class GeMAdapter(ListingAdapter):
    deep_replaces_quick = True
    query_numbers = {key: number for number, key in enumerate(DEEP_SEARCH_TERMS, start=1)}

    def __init__(self):
        configured_cap = os.getenv("CRITICALCARE_GEM_DEEP_PAGE_CAP", str(DEFAULT_DEEP_CAP))
        if not re.fullmatch(r"[1-9][0-9]?", configured_cap) or int(configured_cap) > MAX_DEEP_CAP:
            raise ValueError(f"CRITICALCARE_GEM_DEEP_PAGE_CAP must be an integer from 1 to {MAX_DEEP_CAP}.")
        self.deep_page_cap = int(configured_cap)
        self.quick_pages = tuple(PageSpec(key, number, LISTING) for number, key in enumerate(SEARCH_TERMS, start=1))
        super().__init__("gem", self.quick_pages, parse_listing,
                         "gem-ongoing-keywords-v3", SCOPE)

    def plan(self) -> list[PageSpec]:
        return list(self.quick_pages)

    def plan_deep(self) -> list[PageSpec]:
        return [self.deep_page(key, 1, self.deep_page_cap) for key in DEEP_SEARCH_TERMS]

    def plan_comprehensive(self, start: date | None = None) -> list[PageSpec]:
        first_day = start or datetime.now(ZoneInfo("Asia/Kolkata")).date()
        pages = []
        for query in REGIONAL_QUERIES:
            begin = first_day
            for window, length in enumerate(query.windows):
                end = begin + timedelta(days=length - 1)
                pages.append(self.regional_page(query, window, begin, end, 1))
                begin = end + timedelta(days=1)
        return pages

    @staticmethod
    def regional_page(query, window, start, end, ordinal):
        index, _ = REGIONAL_BY_KEY[query.key]
        key = f"deep:regional-{query.key}:w{window}:{start.isoformat()}:{end.isoformat()}:{ordinal}"
        return PageSpec(key, 1000 * ordinal + 100 * window + index, ADVANCED)

    @classmethod
    def regional_position(cls, page):
        if page is None or page.url != ADVANCED:
            return None
        match = re.fullmatch(r"deep:regional-([a-z0-9-]+):w([0-9]):(\d{4}-\d{2}-\d{2}):(\d{4}-\d{2}-\d{2}):([1-9][0-9]*)", page.key, re.ASCII)
        if not match:
            return None
        key, window, start, end, ordinal = match.groups()
        if key not in REGIONAL_BY_KEY:
            return None
        _, query = REGIONAL_BY_KEY[key]
        try:
            start, end = date.fromisoformat(start), date.fromisoformat(end)
            window, ordinal = int(window), int(ordinal)
        except ValueError:
            return None
        if (window >= len(query.windows) or (end - start).days + 1 != query.windows[window]
                or page != cls.regional_page(query, window, start, end, ordinal)):
            return None
        return query, window, start, end, ordinal

    @classmethod
    def deep_page(cls, key: str, ordinal: int, cap: int | None) -> PageSpec:
        # Keep query numbers append-only. Page numbers interleave searches at the same depth.
        prefix = f"deep:{key}:cap{cap}" if cap is not None else f"deep:{key}"
        return PageSpec(f"{prefix}:{ordinal}", 100 * ordinal + cls.query_numbers[key], LISTING)

    @classmethod
    def deep_position(cls, page: PageSpec | None):
        if page is None:
            return None
        match = re.fullmatch(r"deep:([a-z0-9-]+):(?:cap([1-9][0-9]?):)?([1-9][0-9]?)", page.key)
        if not match:
            return None
        key, configured_cap, position = match.groups()
        cap = int(configured_cap) if configured_cap else None
        ordinal = int(position)
        if (key in cls.query_numbers and ordinal <= (cap or MAX_DEEP_CAP) <= MAX_DEEP_CAP
                and page == cls.deep_page(key, ordinal, cap)):
            return key, ordinal, cap
        return None

    def accepts_page(self, page: PageSpec | None) -> bool:
        return page in self.quick_pages or self.deep_position(page) is not None or self.regional_position(page) is not None

    def fetch(self, page: PageSpec) -> FetchedPage:
        regional = self.regional_position(page)
        if regional:
            return self.fetch_regional(page, *regional)
        position = self.deep_position(page)
        if page not in self.quick_pages and position is None:
            raise FetchError("UNSUPPORTED_PAGE", "The requested page is outside the verified GeM searches.")
        check_robots(LISTING, ROBOTS)
        check_robots(SEARCH, ROBOTS)
        checkpoint_cap = None
        if position is None:
            query_key, ordinal, cap = page.key, 1, 1
            body = submit_search(SEARCH_TERMS[query_key])
        else:
            query_key, ordinal, checkpoint_cap = position
            # Older runs used the original default without storing it in the key.
            cap = checkpoint_cap if checkpoint_cap is not None else max(DEFAULT_DEEP_CAP, ordinal)
            body = submit_search(DEEP_SEARCH_TERMS[query_key], ordinal)
        try:
            notices, total = parse_result_page(body.decode("utf-8-sig"), ordinal)
        except (ValueError, OverflowError, RecursionError):
            if has_captcha(body.decode("utf-8", errors="replace")):
                raise FetchError("CAPTCHA_REQUIRED", "GeM explicitly requested a CAPTCHA.") from None
            raise FetchError("PARSE_ERROR", "GeM returned an unverified page of search results.") from None
        reported_pages = (total + PAGE_SIZE - 1) // PAGE_SIZE
        followups = tuple(self.deep_page(query_key, later, checkpoint_cap)
                          for later in range(ordinal + 1, min(reported_pages, cap) + 1))
        scope_limit = None
        if reported_pages > cap:
            scope_limit = f"GeM search scope covers the first {cap} result page(s) per query."
        return FetchedPage(notices, len(body), sha256(body).hexdigest(), page, followups, total, scope_limit)

    def fetch_regional(self, page, query, window, start, end, ordinal):
        body = submit_advanced(query, start, end, ordinal)
        if is_empty_advanced_result(body):
            if ordinal != 1:
                raise FetchError("RESULT_SET_CHANGED", "GeM no longer returns a previously reported result page. Recheck this search.")
            notices, total = [], 0
        else:
            try:
                notices, total = parse_result_page(body.decode("utf-8-sig"), ordinal)
                if any(not n["listed_end_date"] or not start.isoformat() <= n["listed_end_date"] <= end.isoformat()
                       for n in notices):
                    raise ValueError("GeM returned results outside the submitted closing window.")
            except (ValueError, OverflowError, RecursionError):
                if has_captcha(body.decode("utf-8", errors="replace")):
                    raise FetchError("CAPTCHA_REQUIRED", "GeM explicitly requested a CAPTCHA.") from None
                raise FetchError("PARSE_ERROR", "GeM returned an unverified advanced search page or closing date.") from None
        followups = ()
        if ordinal * PAGE_SIZE < total:
            followups = (self.regional_page(query, window, start, end, ordinal + 1),)
        return FetchedPage(notices, len(body), sha256(body).hexdigest(), page, followups, total)
