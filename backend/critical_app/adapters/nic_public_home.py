"""GePNIC 2X public rolling notices. No search, account or challenge submission."""

from hashlib import sha256
import json
from urllib.parse import urlsplit

from critical_app.processing_metrics import measure

from .institutional_candidates import equipment_signals
from .listings import stable_hash
from .nic_endpoints import PORTALS
from .nic_tender_fields import listed_datetime
from .public_http import HTML_LIMIT, check_robots, has_captcha, public_session, public_get, request_public_page
from .types import FetchedPage, FetchError, PageSpec

PUBLIC_HOME = {"chandigarh-etenders": "chd", "jk-etenders": "jnk"}
HOME_SERVICE = "nggepnic_home_service/home/"
SECTIONS = (
    ("latestTenders", "tenderTitle", "tender"),
    ("latestCorregendum", "corrigendumTitle", "corrigendum"),
)


def _home_json(body: bytes) -> dict:
    try:
        result = json.loads(body)
    except (ValueError, RecursionError):
        if has_captcha(body.decode("utf-8", errors="replace")):
            raise FetchError("CAPTCHA_REQUIRED", "The public home page requires human verification.") from None
        raise FetchError("PARSE_ERROR", "The portal did not return public home data.") from None
    if not isinstance(result, dict):
        raise FetchError("PARSE_ERROR", "The public home response format changed.")
    if result.get("captchaRequired") or result.get("isCaptchaRequired"):
        raise FetchError("CAPTCHA_REQUIRED", "The public home page requires human verification.")
    return result


def parse_public_home(body: bytes, root: str) -> list[dict]:
    result = _home_json(body)
    notices = []
    for section, title_field, kind in SECTIONS:
        group = result.get(section)
        if not isinstance(group, dict) or group.get("isEnable") is not True:
            raise FetchError("PARSE_ERROR", "A public home listing is missing or disabled.")
        rows = group.get(section + "List")
        if not isinstance(rows, list) or not rows:
            raise FetchError("PARSE_ERROR", "The public home listing has no verifiable rows.")
        for row in rows:
            if not isinstance(row, dict) or not all(
                isinstance(row.get(field), str) for field in (title_field, "referenceNo", "closingDate", "BidOpeningDate")
            ):
                raise FetchError("PARSE_ERROR", "A public home row has an unexpected layout.")
            title = " ".join(row[title_field].split())
            reference = " ".join(row["referenceNo"].split())
            closing_text = row["closingDate"].strip()
            closing = listed_datetime(closing_text)
            opening = listed_datetime(row["BidOpeningDate"].strip())
            if not title or not (closing or opening):
                raise FetchError("PARSE_ERROR", "A public home row is missing its title or dates.")
            # Keep the same identity as the legacy NIC tables. The opaque id
            # may expire with the session and is not an issuer's tender ID.
            notices.append({
                "key": stable_hash(kind, reference, title, closing_text if kind == "corrigendum" or not reference else ""),
                "kind": kind, "reference": reference or None, "url": root,
                **equipment_signals(title, kind == "tender"),
                "listed_closing": closing, "listed_opening": opening,
            })
    return notices


def fetch_public_home(source: str, page: PageSpec) -> FetchedPage:
    if source not in PUBLIC_HOME or page != PageSpec("latest-home", 1, PORTALS[source]):
        raise FetchError("UNSUPPORTED_PAGE", "The page is outside the reviewed GePNIC home listing.")
    root = f"https://{urlsplit(PORTALS[source]).netloc}/"
    robots = root + "robots.txt"
    check_robots(root, robots)
    opener = public_session()

    def get_home(path: str, content_type: str) -> bytes:
        url = root + HOME_SERVICE + path
        check_robots(url, robots)
        return public_get(url, content_type=content_type, limit=HTML_LIMIT, opener=opener, referer=root)

    status = get_home("getToken", "text/plain")
    if status.strip() != b"Server is up":
        raise FetchError("UNEXPECTED_RESPONSE", "The portal did not start a public home session.")
    metadata = get_home("get-home-page-content-by-portal-url", "application/json")
    portal = _home_json(metadata)
    if (portal.get("portalUrl") != root or portal.get("code") != PUBLIC_HOME[source]
            or portal.get("multistatePortal") is not False or portal.get("subDomainName")):
        raise FetchError("UNEXPECTED_RESPONSE", "The public home session belongs to a different portal.")
    url = root + HOME_SERVICE + "get-home-page-active-tenders"
    check_robots(url, robots)
    # The public home app sends the menu panel index (1). This is independent
    # of the human-assisted organisation and date search forms.
    with measure("source_request") as measurement:
        body = request_public_page(url, content_type="application/json", limit=HTML_LIMIT,
                                   opener=opener, referer=root, data=b"1")
        measurement["byte_length"] = len(body)
    with measure("listing_parsing", len(body)):
        notices = parse_public_home(body, root)
    return FetchedPage(
        notices, len(body) + len(status) + len(metadata), sha256(body).hexdigest(), page,
        scope_limit="Public rolling GePNIC home sample only. Buyer searches, documents and legal status remain separate.",
    )
