"""Exact official routes and bounded document or source lookups for verification."""
from dataclasses import dataclass
from datetime import datetime, timedelta, timezone
from hashlib import sha256
import json
from pathlib import PurePosixPath
import re
from urllib.parse import quote, unquote, urlsplit, urlunsplit
from zoneinfo import ZoneInfo

from critical_app.adapters import ADAPTERS, gem, skims
from critical_app.adapters.amritsar import amritsar_document_url
from critical_app.adapters.haryana_bps import document_route as bps_document
from critical_app.adapters.punjab_bfuhs import document_route as bfuhs_document
from critical_app.adapters.himalayan_institutions import document_route as himalayan_document
from critical_app.adapters.aiims_jammu import (
    ADAPTER as JAMMU_ADAPTER, DIRECT_JAMMU_AUTOMATION_ENABLED, HOST as JAMMU_HOST, PAGES as JAMMU_PAGES,
    SOURCE as JAMMU_SOURCE, document_route as jammu_document,
)
from critical_app.adapters.north_institutions import ADAPTERS as NORTH_INSTITUTION_ADAPTERS, document_route as north_document
from critical_app.adapters.bilaspur import BilaspurAdapter
from critical_app.adapters.kcgmc_expansion import SOURCE_KEY as KCGMC_SOURCE, fetch_kcgmc_document_viewer, kcgmc_viewer_id
from critical_app.adapters.chamba import SOURCE as CHAMBA_SOURCE, chamba_attachment
from critical_app.adapters.gem_corrigenda import check_corrigendum
from critical_app.adapters.gem_global import GEM_GLOBAL_ORIGINAL
from critical_app.adapters.gem_public_status import ongoing_response
from critical_app.adapters.hites import SOURCE as HITES_SOURCE, document_route as hites_document
from critical_app.adapters.hll import (
    HOST as HLL_HOST,
    LISTING as HLL_LISTING,
    HLLAdapter,
    current_page as hll_page,
    current_position as hll_position,
    enrich_notice as enrich_hll_notice,
    first_party_url as hll_file_url,
)
from critical_app.adapters.jkmscl import LISTING as JKMSCL_LISTING, SOURCE_KEY as JKMSCL_SOURCE, document_url as jkmscl_document_url
from critical_app.adapters.institutional import (
    IGMC_SOURCE, IGMC_URL, UHSR_SOURCE, UHSR_URL, igmc_document, uhsr_document_url,
)
from critical_app.adapters.listings import stable_hash
from critical_app.adapters.public_http import HTML_LIMIT, check_robots, has_captcha, public_get
from critical_app.adapters.punjab_institutions import ICMR, NHM, PATIALA, document_route as punjab_document_route
from critical_app.adapters.rishikesh import LISTING as RISHIKESH_LISTING, RishikeshAdapter, document_url as rishikesh_document
from critical_app.adapters.regional_notices import regional_document
from critical_app.adapters.shkm import SOURCE as SHKM_SOURCE, shkm_document
from critical_app.adapters.types import FetchError
from critical_app.amendment_documents import UPLOAD_HOST, upload_reference
from critical_app.delivery_geography import classify_delivery
from critical_app.document_extract import MAX_DOCUMENT_BYTES

IST = ZoneInfo("Asia/Kolkata")
BILASPUR_LISTINGS = {page.url: page for page in BilaspurAdapter().pages}
HLL_LISTINGS = {page.url: page for page in HLLAdapter().pages}
JAMMU_LISTINGS = {page.url: page for page in JAMMU_PAGES}
RISHIKESH_LISTINGS = {page.url: page for page in RishikeshAdapter().plan_deep()}
BILASPUR = {"aiimsbilaspur.edu.in", "www.aiimsbilaspur.edu.in"}
REGIONAL_INSTITUTION_LISTINGS = {
    "skims_listing": "skims",
    "hmscl_listing": "hmscl",
    "amritsar_listing": "gmc-amritsar",
    "garhwal_listing": "gmc-srinagar-garhwal",
    "gmsh_listing": "gmsh-sector16",
    "nerchowk_listing": "slbsgmch-nerchowk",
}
_REGIONAL_PAGES = {
    kind: {page.url: page for page in (ADAPTERS[source].plan_deep() if source == "skims" else ADAPTERS[source].plan())}
    for kind, source in REGIONAL_INSTITUTION_LISTINGS.items()
}
INSTITUTION_LISTINGS = {
    "bilaspur_listing": "aiims-bilaspur",
    "rishikesh_listing": "aiims-rishikesh",
    "hll_listing": "hll",
    "jammu_listing": JAMMU_SOURCE,
    **REGIONAL_INSTITUTION_LISTINGS,
}
AUTOMATIC_SOURCES = tuple(dict.fromkeys(source for source in (
    "bps-gmc", "bfuhs", "rpgmc-tanda", "hnbumu",
    "gem", "gem-global", JAMMU_SOURCE, HITES_SOURCE, *NORTH_INSTITUTION_ADAPTERS, *INSTITUTION_LISTINGS.values(), UHSR_SOURCE, IGMC_SOURCE, CHAMBA_SOURCE, SHKM_SOURCE,
    JKMSCL_SOURCE, KCGMC_SOURCE, ICMR, PATIALA, NHM,
) if source != JAMMU_SOURCE or DIRECT_JAMMU_AUTOMATION_ENABLED))
MIME = {"pdf": "application/pdf", "html": "text/html", "htm": "text/html", "csv": "text/csv",
        "xlsx": "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet",
        "xls": "application/vnd.ms-excel"}


def document_route(value):
    if not isinstance(value, str) or len(value) > 1600 or not value.isprintable():
        return None
    try:
        url = urlsplit(value)
        if url.scheme != "https":
            return None
        if url.netloc == JAMMU_HOST:
            return jammu_document(value) if DIRECT_JAMMU_AUTOMATION_ENABLED else None
        if kcgmc_viewer_id(value):
            return value, "pdf"
        if route := bps_document(value) or bfuhs_document(value) or himalayan_document(value):
            return route
        if route := hites_document(value) or north_document(value):
            return route
        if route := regional_document(value):
            return route
        if url.netloc == "www.gmc.edu.in" and (link := amritsar_document_url(value)):
            return link, "pdf"
        if url.netloc == "skims.ac.in" and (link := skims.document_url(value)):
            return link, "pdf"
        if url.netloc == UPLOAD_HOST:
            return (value, "pdf") if upload_reference(value) else None
        if url.netloc in {"www.icmr.gov.in", "tenders.gmcpatiala.edu.in", "nhm.punjab.gov.in"}:
            return punjab_document_route(value)
        if url.netloc == "igmcshimla.edu.in":
            link = igmc_document(IGMC_URL, value)
            return (link[1], "pdf") if link else None
        if url.netloc == "uhsr.ac.in":
            link = uhsr_document_url(UHSR_URL, value)
            return (link, "pdf") if link else None
        if url.netloc == "gmcmewat.ac.in":
            link = shkm_document(value)
            return (link[1], "pdf") if link else None
        if url.netloc == "gmcchamba.edu.in":
            link = chamba_attachment(value)
            return link if link and link[1] == "pdf" else None
        if url.netloc == urlsplit(HLL_HOST).netloc:
            return (value, "pdf") if hll_file_url(value, "/file/download/reference/") else None
        if url.netloc == urlsplit(JKMSCL_LISTING).netloc and url.path.startswith("/pdf/"):
            link = jkmscl_document_url(JKMSCL_LISTING, [value])
            return (link, "pdf") if link and link.casefold().endswith(".pdf") else None
        path = unquote(url.path)
        if (url.query or url.fragment or not path.isprintable()
                or any(c in path for c in ("\\", "?", "#", "%")) or "//" in path
                or any(part in {".", ".."} for part in path.split("/"))):
            return None
        if url.netloc == "bidplus.gem.gov.in" and re.fullmatch(
            r"/(?:showbidDocument|showradocumentPdf|showdirectradocumentPdf)/[1-9][0-9]{0,17}", path,
        ):
            return value, "pdf"
        if url.netloc == "bidplus-global.gem.gov.in" and GEM_GLOBAL_ORIGINAL.fullmatch(path):
            return urlunsplit(("https", url.netloc, path, "", "")), "pdf"
        kind = PurePosixPath(path).suffix.lower()[1:]
        if url.netloc in BILASPUR and path.startswith("/sites/default/files/") and kind in MIME:
            return urlunsplit(("https", url.netloc, quote(path,safe="/-._~"), "", "")), kind
        if url.netloc == "aiimsrishikesh.edu.in" and rishikesh_document(RISHIKESH_LISTING, value):
            return urlunsplit(("https", url.netloc, quote(path,safe="/-._~"), "", "")), "pdf"
    except (UnicodeError, ValueError):
        pass
    return None


def retrieve_document(url):
    route = document_route(url)
    if not route:
        raise FetchError("UNSUPPORTED_ROUTE", "No reviewed public attachment route is available.")
    url, kind = route
    if kcgmc_viewer_id(url):
        url = fetch_kcgmc_document_viewer(url)
    check_robots(url, f"https://{urlsplit(url).netloc}/robots.txt")
    body = public_get(url, content_type={MIME[kind], "application/octet-stream"}, limit=MAX_DOCUMENT_BYTES)
    if kind not in {"html", "htm"} and body.lstrip().startswith(b"<"):
        if has_captcha(body[:2_000_000].decode("utf-8", errors="replace")):
            raise FetchError("CAPTCHA_REQUIRED", "The portal requested human verification.")
        raise FetchError("UNEXPECTED_RESPONSE", "The official attachment returned HTML instead of a document.")
    if not body or (kind == "pdf" and not body.startswith(b"%PDF-")):
        raise FetchError("UNEXPECTED_RESPONSE", "The official attachment had an unexpected file header.")
    if kind in {"html", "htm"} and has_captcha(body.decode("utf-8", errors="replace")):
        raise FetchError("CAPTCHA_REQUIRED", "The portal requested human verification.")
    return body, kind


def _hll_reference_matches(notice, expected):
    if not expected:
        return False
    ref = (notice.get("reference") or "").upper()
    inst = (notice.get("institution_reference") or "").upper()
    if ref == expected or inst == expected:
        return True
    short = re.fullmatch(r"HLL/.+ & GEM/([0-9]{4})/([1-9][0-9]{3,17})", inst)
    if short:
        year, number = short.groups()
        return expected in {f"GEM/{year}/B/{number}", f"GEM/{year}/R/{number}"}
    return False


def institution_listing_page(kind, url):
    """Map exactly the registered first-party verification GETs."""
    return _REGIONAL_PAGES.get(kind, {}).get(url)


def institution_listing_kind(source, url):
    return next((kind for kind, publisher in REGIONAL_INSTITUTION_LISTINGS.items()
                 if source == publisher and institution_listing_page(kind, url)), None)


def _enrich_hll_notice(notice):
    if "listing_notice_id" in notice:
        return None
    detail_url = notice.get("notice_url")
    if not detail_url or not hll_file_url(detail_url, "/tender/view/reference/"):
        return None
    check_robots(detail_url, HLL_HOST + "/robots.txt")
    body = public_get(detail_url, content_type="text/html", limit=HTML_LIMIT)
    try:
        enrich_hll_notice(notice, body.decode("utf-8-sig"))
    except (ValueError, UnicodeError):
        if has_captcha(body.decode("utf-8", errors="replace")):
            raise FetchError("CAPTCHA_REQUIRED", "HLL requested a CAPTCHA for a tender detail.") from None
        raise FetchError("PARSE_ERROR", "An HLL tender detail no longer matches its listing.") from None
    return sha256(body).hexdigest()


def _normalize_hll_notice(notice):
    if not notice.get("listed_end_date") and notice.get("listed_end_date_text"):
        day, _ = indian_deadline(" ".join(str(notice["listed_end_date_text"]).split()))
        if day:
            notice["listed_end_date"] = day.isoformat()
    return notice


def _merge_hll_supplementals(primary, supplementals):
    linked = list(primary.get("linked_notices") or [])
    seen = {link["url"] for link in linked if isinstance(link, dict) and link.get("url")}
    if primary.get("url"):
        seen.add(primary["url"])
    unreviewed = primary.get("unreviewed_related_count", 0)
    for supp in supplementals:
        added = 0
        candidates = []
        supp_url = supp.get("url")
        if isinstance(supp_url, str) and hll_file_url(supp_url, "/file/download/reference/"):
            candidates.append({"label": supp.get("listing_title") or "Amendment", "url": supp_url})
        for item in supp.get("linked_notices") or ():
            if isinstance(item, dict) and item.get("url"):
                candidates.append(item)
        for item in candidates:
            if item["url"] not in seen:
                seen.add(item["url"])
                linked.append(item)
                added += 1
        supp_unreviewed = supp.get("unreviewed_related_count", 0)
        unreviewed += supp_unreviewed
        if added == 0 and supp_unreviewed == 0:
            unreviewed += 1
    primary["linked_notices"] = linked
    primary["unreviewed_related_count"] = unreviewed


@dataclass(frozen=True)
class HLLListingProgress:
    continuation: dict | None = None
    result: tuple[list[dict], str] | None = None


HLL_MAX_LOOKUP_PAGES = 128
HLL_MAX_LOOKUP_MATCHES = 32
HLL_MAX_CHECKPOINT_BYTES = 256_000
HLL_MAX_SNAPSHOT_AGE = timedelta(minutes=10)


def _hll_checkpoint(state, url, reference, *, allow_expired=False):
    error = FetchError("LISTING_UNCONFIRMED", "The bounded HLL listing lookup could not be completed.")
    if (not isinstance(state, dict) or state.keys() != {
        "version", "url", "reference", "started_at", "page", "detail", "fingerprints", "matches",
    } or state["version"] != 1 or (state["url"], state["reference"]) != (url, reference)):
        raise error
    try:
        started_at = datetime.fromisoformat(state["started_at"])
    except (TypeError, ValueError) as exc:
        raise error from exc
    if started_at.utcoffset() != timedelta(0):
        raise error
    age = datetime.now(timezone.utc) - started_at
    if age < timedelta(0) or (not allow_expired and age > HLL_MAX_SNAPSHOT_AGE):
        raise FetchError("RESULT_SET_CHANGED", "The HLL register snapshot expired. Start a new verification lookup.")
    page, detail, fingerprints, matches = (state[f] for f in ("page", "detail", "fingerprints", "matches"))
    if (not isinstance(matches, list) or len(matches) > HLL_MAX_LOOKUP_MATCHES
            or not isinstance(fingerprints, list) or len(fingerprints) > HLL_MAX_LOOKUP_PAGES + HLL_MAX_LOOKUP_MATCHES
            or any(not isinstance(digest, str) or len(digest) != 64 for digest in fingerprints)
            or type(detail) is not int or not 0 <= detail <= len(matches)
            or page is not None and (type(page) is not int or not 1 <= page <= HLL_MAX_LOOKUP_PAGES
                                     or detail or len(fingerprints) != page - 1)
            or page is None and not fingerprints):
        raise error
    urls = set()
    for notice in matches:
        if (not isinstance(notice, dict)
                or any(not isinstance(notice.get(f), str) for f in ("notice_url", "listing_title", "institution_reference"))
                or any(notice.get(f) is not None and not isinstance(notice[f], str) for f in ("reference", "url"))
                or not hll_file_url(notice["notice_url"], "/tender/view/reference/")
                or not _hll_reference_matches(notice, reference) or notice["notice_url"] in urls):
            raise error
        urls.add(notice["notice_url"])
    try:
        size = len(json.dumps(state, ensure_ascii=True, allow_nan=False))
    except (TypeError, ValueError, RecursionError) as exc:
        raise error from exc
    if size > HLL_MAX_CHECKPOINT_BYTES:
        raise error


def hll_lookup_unit(url, reference, continuation=None, *, allow_expired=False):
    """Identify the next validated GET. Recovery may identify an expired checkpoint for hold reporting."""
    if not hll_position(url) or not isinstance(reference, str) or not 1 <= len(reference) <= 512:
        raise FetchError("UNSUPPORTED_ROUTE", "This source has no reviewed status or amendment lookup.")
    if continuation is None:
        return hll_page(1).key, HLL_LISTING
    _hll_checkpoint(continuation, url, reference.upper(), allow_expired=allow_expired)
    if continuation["page"] is not None:
        page = hll_page(continuation["page"])
        return page.key, page.url
    if continuation["detail"] < len(continuation["matches"]):
        next_url = continuation["matches"][continuation["detail"]]["notice_url"]
        return "detail:" + next_url.rsplit("/", 1)[1], next_url
    raise FetchError("LISTING_UNCONFIRMED", "The saved HLL listing lookup has no remaining operation.")


def advance_hll_listing(url, reference, continuation=None):
    """Advance an exact HLL reference by one reviewed register page or detail."""
    hll_lookup_unit(url, reference, continuation)
    expected = reference.upper()
    if continuation is None:
        state = {"version": 1, "url": url, "reference": expected, "page": 1, "detail": 0,
                 "started_at": datetime.now(timezone.utc).isoformat(),
                 "fingerprints": [], "matches": []}
    else:
        state = {**continuation, "fingerprints": list(continuation["fingerprints"]),
                 "matches": [dict(notice) for notice in continuation["matches"]]}
    matches, fingerprints = state["matches"], state["fingerprints"]
    if state["page"] is not None:
        page = hll_page(state["page"])
        fetched = HLLAdapter().fetch_register_page(page)
        next_page = hll_page(state["page"] + 1)
        if fetched.page != page or fetched.followups not in ((), (next_page,)):
            raise FetchError("PARSE_ERROR", "HLL's register returned a different pagination checkpoint.")
        state["page"] = state["page"] + 1 if fetched.followups else None
        fingerprints.append(fetched.content_fingerprint)
        matches.extend(dict(notice) for notice in fetched.data if _hll_reference_matches(notice, expected))
    elif state["detail"] < len(matches):
        notice = matches[state["detail"]]
        extra = _enrich_hll_notice(notice)
        if extra:
            fingerprints.append(extra)
        state["detail"] += 1
    _hll_checkpoint(state, url, expected)
    if state["page"] is not None:
        return HLLListingProgress(continuation=state)
    primaries = [notice for notice in matches if notice.get("kind") != "supplemental"]
    if len(primaries) > 1:
        raise FetchError("LISTING_UNCONFIRMED", "Multiple HLL primary notices name the exact reference.")
    if state["detail"] < len(matches):
        return HLLListingProgress(continuation=state)
    if primaries:
        _normalize_hll_notice(primaries[0])
        _merge_hll_supplementals(primaries[0], [notice for notice in matches if notice.get("kind") == "supplemental"])
    digest = fingerprints[0] if len(fingerprints) == 1 else stable_hash(*fingerprints)
    return HLLListingProgress(result=(primaries, digest))


def fetch_listing(kind, url, reference):
    if page := institution_listing_page(kind, url):
        if kind == "skims_listing":
            # The discovery adapter also opens linked articles. This operation
            # is scoped to a single register page and its saved route hold.
            check_robots(url, skims.ROBOTS)
            body = public_get(url, content_type="text/html", limit=HTML_LIMIT)
            try:
                html = body.decode("utf-8-sig")
                if has_captcha(html):
                    raise FetchError("CAPTCHA_REQUIRED", "The SKIMS register requires human verification.")
                notices, _, _ = skims.read_listing(html, page)
            except ValueError:
                raise FetchError("PARSE_ERROR", "The SKIMS register did not match the reviewed listing.") from None
            return notices, sha256(body).hexdigest()
        result = ADAPTERS[REGIONAL_INSTITUTION_LISTINGS[kind]].fetch(page)
        return result.data, result.content_fingerprint
    if kind == "jammu_listing" and url in JAMMU_LISTINGS:
        if not DIRECT_JAMMU_AUTOMATION_ENABLED:
            raise FetchError("USER_DISABLED", "Direct AIIMS Jammu retrieval is disabled. Use an independently permitted issuer route.")
        page = JAMMU_ADAPTER.fetch(JAMMU_LISTINGS[url])
        return page.data, page.content_fingerprint
    if kind == "bilaspur_listing" and url in BILASPUR_LISTINGS:
        page = BilaspurAdapter().fetch(BILASPUR_LISTINGS[url])
        return page.data, page.content_fingerprint
    if kind == "rishikesh_listing" and url in RISHIKESH_LISTINGS:
        page = RishikeshAdapter().fetch(RISHIKESH_LISTINGS[url])
        return page.data, page.content_fingerprint
    if kind == "hll_listing" and hll_position(url):
        progress = advance_hll_listing(url, reference)
        while progress.continuation is not None:
            progress = advance_hll_listing(url, reference, progress.continuation)
        return progress.result
    if kind == "gem_status" and gem.BID_NUMBER.fullmatch(reference) and url == gem.LISTING:
        check_robots(gem.LISTING, gem.ROBOTS)
        check_robots(gem.SEARCH, gem.ROBOTS)
        session = gem.public_search_session()
        body = ongoing_response(reference, session)
        try:
            notices, _ = gem.parse_result_page(body.decode("utf-8-sig"), 1, include_portal_identity=True)
            matching = [notice for notice in notices if notice["reference"] == reference]
            if len(matching) == 1:
                matching[0]["gem_amendment"] = check_corrigendum(session, matching[0])
            return notices, sha256(body).hexdigest()
        except (UnicodeError, TypeError, ValueError, OverflowError):
            if has_captcha(body.decode("utf-8", errors="replace")):
                raise FetchError("CAPTCHA_REQUIRED", "The portal requested human verification.") from None
            raise FetchError("PARSE_ERROR", "The official bid status response could not be interpreted.") from None
    raise FetchError("UNSUPPORTED_ROUTE", "This source has no reviewed status or amendment lookup.")


def indian_deadline(value):
    if not value:
        return None, None
    for day_format in ("%d-%m-%Y", "%d/%m/%Y", "%d.%m.%Y", "%Y-%m-%d"):
        for suffix in (" %H:%M:%S", " %H:%M", " %I:%M %p", ""):
            try:
                parsed = datetime.strptime(value.strip(), day_format+suffix)
                return parsed.date(), parsed.replace(tzinfo=IST) if suffix else None
            except ValueError:
                continue
    return None, None


def delivery_region(address, office=""):
    return classify_delivery(address, office).region_key


