"""Exact searches on the publicly offered GeM status filters."""

from datetime import datetime
from hashlib import sha256
import json
import re
from urllib.parse import urlencode
from urllib.request import Request

from . import gem
from .types import FetchError


def search_payload(ordinal=1, *, reference=None, mode="ongoing_bids"):
    sorting = {"ongoing_bids": "Bid-End-Date-Oldest", "bidrastatus": "Bid-End-Date-Latest",
               "cancelled_bids": "Bid-Start-Date-Latest"}
    payload = {
        "param": {"searchBid": reference or "", "searchType": "exact" if reference else "fullText"},
        "filter": {"bidStatusType": mode, "byType": "all", "highBidValue": "",
                   "byEndDate": {"from": "", "to": ""}, "sort": sorting[mode]},
    }
    if mode == "cancelled_bids":
        payload["filter"]["byStatus"] = ""
    if ordinal > 1:
        payload["page"] = ordinal
    return payload


def check_search_controls(html, mode):
    controls = gem.SearchControls()
    controls.feed(html)
    expected = ("searchType('exact')", "window.param['searchType'] = type",
                "window.param['searchBid'] = searchparam", f"bidStatusTypeFilter('{mode}')",
                "postdata['param'] = window.param", "postdata['filter'] = window.filter")
    if not controls.has_submit or not all(part in html for part in expected):
        raise FetchError("PARSE_ERROR", "GeM changed its public exact search or status filter.")


def ongoing_response(reference, session):
    check_search_controls(session[2], "ongoing_bids")
    return gem.submit_search(reference, require_end_clock=True, exact=True, session=session)


def post_form(opener, headers, listing, endpoint, origin, field, token, payload):
    request = Request(endpoint, data=urlencode({"payload": json.dumps(payload), field: token}).encode(),
                      headers={**headers, "Accept": "application/json, text/html",
                               "Content-Type": "application/x-www-form-urlencoded; charset=UTF-8",
                               "Origin": origin, "Referer": listing, "X-Requested-With": "XMLHttpRequest"})
    return gem.request_body(opener, request, {"application/json", "text/html"},
                            empty_404=gem.is_empty_advanced_result)


def scalar(row, field):
    """An identity or clock with multiple values cannot support legal evidence."""
    value = row.get(field)
    if isinstance(value, list):
        value = value[0] if len(value) == 1 else None
    return str(value) if type(value) in (str, int) else None


def exact_row(body, reference):
    if gem.is_empty_advanced_result(body):
        return None
    try:
        envelope = json.loads(body)
        if (type(envelope.get("status")) is not int or envelope["status"] != 1
                or type(envelope.get("code")) is not int or envelope["code"] != 200):
            raise ValueError
        result = envelope["response"]["response"]
        total, start, docs = result["numFound"], result["start"], result["docs"]
        if (type(total) is not int or total < 0 or type(start) is not int or start != 0
                or not isinstance(docs, list) or len(docs) != min(total, gem.PAGE_SIZE)
                or any(not isinstance(doc, dict) for doc in docs)):
            raise ValueError
        if total == 1 and scalar(docs[0], "b_bid_number") == reference:
            return docs[0]
    except (AttributeError, KeyError, TypeError, ValueError, UnicodeError, RecursionError):
        if gem.has_captcha(body.decode("utf-8", errors="replace")):
            raise FetchError("CAPTCHA_REQUIRED", "GeM requested human verification.") from None
        raise FetchError("PARSE_ERROR", "GeM returned an unrecognized exact-ID result.") from None
    return None


def source_clock(row, field):
    stamp = scalar(row, field)
    if not stamp or not re.fullmatch(r"[0-9]{4}-[0-9]{2}-[0-9]{2}T[0-9]{2}:[0-9]{2}:[0-9]{2}Z", stamp):
        return None
    try:
        return datetime.strptime(stamp, "%Y-%m-%dT%H:%M:%SZ")
    except ValueError:
        return None


def standard_row(reference, mode, expected_controls):
    gem.check_robots(gem.LISTING, gem.ROBOTS)
    gem.check_robots(gem.SEARCH, gem.ROBOTS)
    opener, headers, html, token = gem.public_search_session()
    check_search_controls(html, mode)
    if not all(part in html for part in expected_controls):
        raise FetchError("PARSE_ERROR", "GeM changed how the selected status is displayed.")
    body = post_form(opener, headers, gem.LISTING, gem.SEARCH, gem.ORIGIN, gem.CSRF_FIELD, token,
                     search_payload(reference=reference, mode=mode))
    return exact_row(body, reference), sha256(body).hexdigest()


def observation(field, value, location, excerpt, url, digest):
    return {"field": field, "value": value, "location": location, "excerpt": excerpt, "url": url, "digest": digest}


def check_cancellation(reference):
    if not re.fullmatch(r"GEM/[0-9]{4}/B/[1-9][0-9]{0,17}", reference or ""):
        raise FetchError("UNSUPPORTED_ROUTE", "The cancelled-bid filter requires an exact GeM bid number.")
    row, digest = standard_row(reference, "cancelled_bids", (
        "if(type=='cancelled_bids')", "Bid-Start-Date-Latest", "if(bidData.b_status==3 || bidData.b_status==5)",
        '>Bid Cancelled</span>', "var doc_lbl = 'showbidDocument'",
    ))
    if not row or scalar(row, "b_status") not in {"3", "5"} or scalar(row, "b_bid_type") != "1":
        return [], digest
    identifier = scalar(row, "b_id")
    if not identifier or not re.fullmatch(r"[1-9][0-9]{0,17}", identifier):
        return [], digest
    evidence = observation("gem_cancelled_status", "Bid Cancelled", "GeM cancelled-bid result",
                           f"{reference} — Bid Cancelled", gem.LISTING, digest)
    return [{"reference": reference, "url": f"{gem.ORIGIN}/showbidDocument/{identifier}",
             "legal_evidence": [evidence]}], digest
