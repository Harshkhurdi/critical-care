"""Read specified public NIC organisation listings through their default links."""

from hashlib import sha256
from http.cookiejar import CookieJar
import re
from urllib.parse import parse_qsl, urljoin, urlsplit
from urllib.request import HTTPCookieProcessor, HTTPSHandler, ProxyHandler, build_opener

from .institutional_candidates import equipment_signals
from .listings import stable_hash
from .nic_tender_fields import TENDER_LABEL, listed_datetime
from .public_http import HTML_LIMIT, TLS_CONTEXT, NoRedirect, check_robots, has_captcha, public_get
from .punjab_haryana_buyers import REGIONAL_ORGANISATIONS, scoped_health_buyer_notice
from .tables import Cell, table_rows
from .types import FetchedPage, FetchError, PageSpec

ENTRY_QUERY = "page=FrontEndTendersByOrganisation&service=page"
SESSION_OPTIONAL_HOSTS = {"eprocure.gov.in", "jktenders.gov.in", "hptenders.gov.in", "etenders.hry.nic.in"}
INDEX_HEADERS = ("S.No", "Organisation Name", "Tender Count")
NOTICE_HEADERS = (
    "S.No", "e-Published Date", "Closing Date", "Opening Date", "Title and Ref.No./Tender ID", "Organisation Chain",
)
SEARCH_CAPTCHA_LABEL = "Provide Captcha and click on Search button to list By Organisation."
CHANDIGARH_ADMINISTRATION = "Chandigarh Administration"
JK_HEALTH = "Health and Medical Education"
RAJOURI_HOSPITAL = ("State health Society NHM J and K", "District Health Society Rajouri", "Govt. District Hospital Rajouri")
# The district hospital also publishes unrelated notices. Tender 2026_HME_306458_1
# names the affiliated hospital in its truncated title as "GMC AH Kheora Raj".
RAJOURI_COLLEGE = re.compile(r"\b(?:GMC|Gov(?:t\.?|ernment) Medical College)(?: AH)?[ ,.-]+(?:Rajouri|Kheora)\b", re.I)
DOON_COLLEGE = "Principal - Government Doon Medical College Dehradun"
GARHWAL_COLLEGE = "Principal Vir Chandra Singh Garhwali Institute of Medical Science and Research"
HALDWANI_COLLEGE = "Principal - Government Medical College Haldwani"
TATA_MEMORIAL = "Tata Memorial Centre"
AIIMS_NEW_DELHI = "All India Institute of Medical Science-New Delhi"
HP_MEDICAL_EDUCATION = "Directorate of Medical Education and Research"
NAHAN_COLLEGE = "Dr. Y S Parmar Government Medical College Nahan"
HP_MEDICAL_BRANCHES = {
    ("Atal Institute of Medical Super Specialities Shimla",): "aimss",
    ("IGMC Shimla", "MS KNSH M and C Shimla"): "kamla-nehru",
}
ORGANISATIONS = {
    **REGIONAL_ORGANISATIONS,
    "cppp": (("tata-memorial-centre", TATA_MEMORIAL), ("aiims-new-delhi", AIIMS_NEW_DELHI)),
    "chandigarh-etenders": (("administration-health", CHANDIGARH_ADMINISTRATION),),
    "jk-etenders": (("health-and-medical-education", JK_HEALTH),),
    "hp-etenders": (
        ("medical-education", HP_MEDICAL_EDUCATION),
        ("medical-services", "Himachal Pradesh Medical Services Corporation Limited"),
        ("health-department", "Department of Health and Family Welfare"),
    ),
    "uttarakhand-etenders": (
        ("base-hospital-kotdwar", "CMS Govt. Base Hospital Kotdwar"),
        ("nhm", "Director (NHM Uttarakhand Health and Family Welfare Society Dehradun)"),
        ("medical-health", "MHFW - DG (Medical Health)"),
        ("gmc-haldwani", HALDWANI_COLLEGE),
        ("gmc-rudrapur", "Principal Government Medical College Rudrapur"),
        ("gmc-doon", DOON_COLLEGE),
        ("gmc-srinagar-garhwal", GARHWAL_COLLEGE),
    ),
}

REVIEWED_HEALTH_BRANCHES = {
    CHANDIGARH_ADMINISTRATION: {
        ("Government Multi Specialty Hospital, Sector 16",): ("chandigarh-health", "gmsh-sector16"),
    },
    JK_HEALTH: {
        ("Govt. Medical College Doda",): ("gmc-doda",),
        ("JK MEDICAL SUPPLIES CORP LTD",): ("jkmscl",),
        ("Purchase Committe Medical College GMC and AH Jmu",): ("gmc-jammu",),
        RAJOURI_HOSPITAL: ("gmc-rajouri",),
    },
    TATA_MEMORIAL: {
        ("Homi Bhabha Cancer Hospital and R C Mohali Punjab",): ("hbch-punjab", "tmc"),
    },
}
INDIVIDUAL_BUYERS = {
    AIIMS_NEW_DELHI: ("aiims-central",),
    DOON_COLLEGE: ("gmc-doon",), GARHWAL_COLLEGE: ("gmc-srinagar-garhwal",),
    HALDWANI_COLLEGE: ("gmc-haldwani",),
}


def organisation_pages(source: str, portal: str) -> list[PageSpec]:
    return [
        PageSpec(f"organisation:{key}", number, f"{portal}?{ENTRY_QUERY}")
        for number, (key, _) in enumerate(ORGANISATIONS.get(source, ()), 200)
    ]


def _rows(html: str, headers: tuple[str, ...]) -> list[list[Cell]]:
    rows = table_rows(html, "table")
    if not rows or tuple(cell.text for cell in rows[0]) != headers:
        raise ValueError("The portal's organisation listing headers changed.")
    return rows[1:-1] if len(rows) > 1 and not rows[-1] else rows[1:]


def organisation_link(html: str, page_url: str, organisation: str) -> tuple[str, int] | None:
    rows = _rows(html, INDEX_HEADERS)
    if not rows or any(len(row) != len(INDEX_HEADERS) for row in rows):
        raise ValueError("The portal did not show a complete default organisation index.")
    published = [row for row in rows if row[1].text == organisation]
    if not published:
        return None
    if len(published) != 1:
        raise ValueError("The portal repeated the requested organisation.")
    count_cell = published[0][2]
    if not re.fullmatch(r"[1-9][0-9]{0,4}", count_cell.text) or len(count_cell.links) != 1:
        raise ValueError("The organisation count or its public link changed.")

    target = urlsplit(urljoin(page_url, count_cell.links[0]))
    entry = urlsplit(page_url)
    fields = parse_qsl(target.query, max_num_fields=5, keep_blank_values=True)
    query = dict(fields)
    names = {"component", "page", "service", "session", "sp"}
    if entry.netloc in SESSION_OPTIONAL_HOSTS and "session" not in query:
        # These publishers also display same-origin count links without a session parameter.
        names.remove("session")
    if (
        (target.scheme, target.netloc, target.path, target.fragment) != (entry.scheme, entry.netloc, entry.path, "")
        or len(fields) != len(names) or set(query) != names
        or not re.fullmatch(r"\$DirectLink(?:_[0-9]{1,5})?", query["component"])
        or query["page"] != "FrontEndTendersByOrganisation" or query["service"] != "direct"
        or query.get("session", "T") != "T"
        or not re.fullmatch(r"S[A-Za-z0-9+/=]{1,512}", query["sp"])
    ):
        raise ValueError("The organisation count does not link to a recognized public listing.")
    return target.geturl(), int(count_cell.text)


def parse_organisation_notices(html: str, page: PageSpec, source: str, organisation: str, count: int) -> list[dict]:
    rows = _rows(html, NOTICE_HEADERS)
    if len(rows) != count:
        raise ValueError("The organisation list differs from its displayed count or now requires pagination.")

    notices = []
    issuer_ids = set()
    for number, row in enumerate(rows, 1):
        if len(row) != len(NOTICE_HEADERS) or row[0].text != str(number) or len(row[4].links) != 1:
            raise ValueError("An organisation result row has an unexpected layout or numbering.")
        label = TENDER_LABEL.fullmatch(row[4].text)
        published, closing, opening = (listed_datetime(cell.text) for cell in row[1:4])
        organisation_chain = row[5].text
        if not label or not published or not closing or not opening or organisation_chain.split("||", 1)[0].strip() != organisation:
            raise ValueError("An organisation row does not match its expected issuer or date fields.")
        title, reference, issuer_id = (part.strip() for part in label.groups())
        if not title or issuer_id in issuer_ids:
            raise ValueError("An organisation row has a missing title or duplicate tender ID.")
        issuer_ids.add(issuer_id)
        notice = {
            "key": stable_hash(source, issuer_id),
            "kind": "tender",
            "reference": issuer_id,
            "listed_reference": reference or None,
            "listed_organisation": organisation_chain,
            "url": page.url,
            **equipment_signals(title, True),
            "listed_published": published,
            "listed_closing": closing,
            "listed_opening": opening,
        }
        scoped = scoped_health_buyer_notice(source, organisation, notice, title)
        if scoped is None:
            continue
        children = tuple(part.strip() for part in organisation_chain.split("||")[1:])
        if organisation in REVIEWED_HEALTH_BRANCHES:
            branches = REVIEWED_HEALTH_BRANCHES[organisation]
            if children not in branches or (children == RAJOURI_HOSPITAL and not RAJOURI_COLLEGE.search(title)):
                continue
            scoped["listed_buyer_scopes"] = list(branches[children])
        elif organisation in INDIVIDUAL_BUYERS:
            scoped["listed_buyer_scopes"] = list(INDIVIDUAL_BUYERS[organisation])
        elif organisation == HP_MEDICAL_EDUCATION:
            if children[:1] == (NAHAN_COLLEGE,):
                scoped["listed_buyer_scopes"] = ["gmc-nahan"]
            elif children in HP_MEDICAL_BRANCHES:
                scoped["listed_buyer_scopes"] = [HP_MEDICAL_BRANCHES[children]]
        notices.append(scoped)
    return notices


def fetch_organisation(page: PageSpec, source: str, portal: str, robots_url: str) -> FetchedPage:
    verified_pages = organisation_pages(source, portal)
    if page not in verified_pages:
        raise FetchError("UNSUPPORTED_PAGE", "The requested organisation is outside the verified listing scope.")
    organisation = dict(ORGANISATIONS[source])[page.key.removeprefix("organisation:")]
    opener = build_opener(
        ProxyHandler({}), HTTPSHandler(context=TLS_CONTEXT), NoRedirect(), HTTPCookieProcessor(CookieJar()),
    )
    check_robots(page.url, robots_url)
    front = public_get(page.url, content_type="text/html", limit=HTML_LIMIT, opener=opener)
    try:
        html = front.decode("utf-8-sig")
        # The CAPTCHA only applies to submitting the search form. The default index
        # provides separate public GET links without submitting or editing the form.
        if has_captcha(html) and SEARCH_CAPTCHA_LABEL not in html:
            raise FetchError("CAPTCHA_REQUIRED", "The source explicitly requested a CAPTCHA to display the listing.")
        target = organisation_link(html, page.url, organisation)
        if target is None:
            scope = f"{organisation} was absent from the public default organisation index at this check."
            return FetchedPage([], len(front), sha256(front).hexdigest(), page, scope_limit=scope)

        url, count = target
        check_robots(url, robots_url)
        body = public_get(url, content_type="text/html", limit=HTML_LIMIT, opener=opener, referer=page.url)
        html = body.decode("utf-8-sig")
        if has_captcha(html):
            raise FetchError("CAPTCHA_REQUIRED", "The source explicitly requested a CAPTCHA on the organisation results.")
        notices = parse_organisation_notices(html, page, source, organisation, count)
    except ValueError as error:
        raise FetchError("PARSE_ERROR", str(error)) from None
    scope = (
        f"Public default organisation listing for {organisation}. "
        "Observed listing dates and buyer chain. Notice documents, historic searches and legal status require separate checks."
    )
    if source in REGIONAL_ORGANISATIONS or organisation in REVIEWED_HEALTH_BRANCHES:
        scope += f" Retained {len(notices)} exact health-buyer records from {count} published parent results."
    return FetchedPage(notices, len(front) + len(body), sha256(body).hexdigest(), page,
                       reported_results=count, scope_limit=scope)
