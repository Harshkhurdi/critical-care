import json
import ssl
from email.message import Message
from http.client import RemoteDisconnected
from io import BytesIO
from urllib.error import URLError
from urllib.parse import parse_qs
from urllib.request import HTTPSHandler, addinfourl

import pytest

from critical_app.adapters import gem, gem_public_status, public_http
from critical_app.adapters.types import FetchError


def form(token):
    return f"""
    <input type="search" id="searchBid">
    <button id="searchBidRA">Search</button>
    <input type="checkbox" id="ongoing_bids">
    <input type="hidden" id="cname" value="{gem.CSRF_FIELD}">
    <input type="hidden" id="chash" value="{token}">
    <script>
    window.filter['bidStatusType'] = 'ongoing_bids';
    const url = '{gem.SEARCH}';
    const fields = {{'{gem.CSRF_FIELD}': '{token}'}};
    const pager = {{onPageClick: function (pageNumber) {{ loadBids(pageNumber); }}}};
    postdata['page'] = page;
    searchType('exact');
    window.param['searchType'] = type;
    window.param['searchBid'] = searchparam;
    bidStatusTypeFilter('ongoing_bids');
    bidStatusTypeFilter('bidrastatus');
    postdata['param'] = window.param;
    postdata['filter'] = window.filter;
    end_date_js = new Date(bidData.final_end_date_sort);
    end_date_js.getUTCDate() end_date_js.getUTCMonth() end_date_js.getUTCFullYear();
    end_date_js.toLocaleTimeString('en-IN', {{timeZone: 'UTC'}});
    </script>
    """


def response(request, body, *, content_type="text/html", code=200, headers=None):
    fields = Message()
    fields["Content-Type"] = content_type
    for name, value in (headers or {}).items():
        fields[name] = value
    result = addinfourl(BytesIO(body), fields, request.full_url, code=code)
    result.msg = "Simulated response"
    return result


@pytest.fixture
def transport(monkeypatch):
    calls, pauses = [], []

    def install(handler):
        class FakeHTTPS(HTTPSHandler):
            def https_open(self, request):
                calls.append((self, request))
                return handler(request)

        monkeypatch.setattr(gem, "HTTPSHandler", FakeHTTPS)
        return calls, pauses

    monkeypatch.setattr(public_http, "uniform", lambda lower, upper: (lower + upper) / 2)
    monkeypatch.setattr(public_http, "sleep", pauses.append)
    return install


def search_attempts(transport, fresh_html=None, failures=1):
    attempts = 0

    def publisher(request):
        nonlocal attempts
        if request.get_method() == "GET":
            token = chr(ord("a") + attempts) * 32
            html = form(token) if fresh_html is None or not attempts else fresh_html(form(token))
            return response(request, html.encode(), headers={"Set-Cookie": f"session={token}; Path=/; Secure"})
        attempts += 1
        if attempts <= failures:
            raise URLError(RemoteDisconnected("No response"))
        return response(request, b"{}", content_type="application/json")

    return transport(publisher)


def test_reset_rebuilds_token_and_cookie_jar_and_carries_forward_the_new_form(transport):
    calls, pauses = search_attempts(transport)
    session = gem.public_search_session()

    assert gem.submit_search("GEM/2026/B/123", 3, exact=True, require_end_clock=True, session=session) == b"{}"

    assert [req.get_method() for _, req in calls] == ["GET", "POST", "GET", "POST"]
    assert [req.full_url for _, req in calls] == [gem.LISTING, gem.SEARCH] * 2
    assert calls[0][0] is calls[1][0] and calls[2][0] is calls[3][0] and calls[0][0] is not calls[2][0]
    assert pauses == [public_http.GEM_DISCONNECT_BACKOFF[0]]
    payloads = []
    for offset, token in enumerate(("a" * 32, "b" * 32)):
        get, post = (req for _, req in calls[offset * 2:offset * 2 + 2])
        assert not get.has_header("Cookie")
        assert post.get_header("Cookie") == f"session={token}"
        assert post.get_header("Connection") == "close"
        assert post.get_header("Referer") == gem.LISTING
        fields = parse_qs(post.data.decode())
        assert fields[gem.CSRF_FIELD] == [token]
        payloads.append(json.loads(fields["payload"][0]))
    assert payloads[0] == payloads[1]
    assert payloads[1]["page"] == 3
    assert payloads[1]["param"] == {"searchBid": "GEM/2026/B/123", "searchType": "exact"}
    opener, _, html, token = session
    assert calls[2][0] in opener.handlers
    assert token == "b" * 32 and token in html


@pytest.mark.parametrize(("transform", "code"), [
    (lambda html: html.replace(gem.CSRF_FIELD, "unknown_token"), "PARSE_ERROR"),
    (lambda html: html.replace("loadBids(pageNumber)", "unverified()"), "PARSE_ERROR"),
    (lambda html: html.replace("searchType('exact')", "unverified()"), "PARSE_ERROR"),
    (lambda html: html.replace("timeZone: 'UTC'", "timeZone: 'Asia/Kolkata'"), "PARSE_ERROR"),
    (lambda html: '<input id="captcha">' + html, "CAPTCHA_REQUIRED"),
])
def test_reset_stops_if_the_new_form_fails_checks(transport, transform, code):
    calls, _ = search_attempts(transport, transform)

    with pytest.raises(FetchError) as error:
        gem.submit_search("GEM/2026/B/123", 2, exact=True, require_end_clock=True)

    assert error.value.error_code == code
    assert [req.get_method() for _, req in calls] == ["GET", "POST", "GET"]


def test_standard_status_rechecks_the_requested_filter_on_reset(monkeypatch, transport):
    monkeypatch.setattr(gem, "check_robots", lambda *_: None)
    calls, _ = search_attempts(transport, lambda html: html.replace("bidStatusTypeFilter('bidrastatus')", ""))

    with pytest.raises(FetchError, match="status filter"):
        gem_public_status.standard_row("GEM/2026/R/123", "bidrastatus", ())

    assert [req.get_method() for _, req in calls] == ["GET", "POST", "GET"]


def test_stale_search_post_keeps_the_existing_attempt_cap(transport):
    calls, pauses = search_attempts(transport, failures=100)

    with pytest.raises(FetchError) as error:
        gem.submit_search("ventilator")

    assert error.value.error_code == "NETWORK_ERROR"
    assert pauses == list(public_http.GEM_DISCONNECT_BACKOFF)
    assert [req.get_method() for _, req in calls] == ["GET", "POST"] * (len(pauses) + 1)


def test_refresh_get_shares_the_post_deadline(monkeypatch, transport):
    clock = 0.0
    timeouts = []

    def now():
        return clock

    def pause(delay):
        nonlocal clock
        clock += delay

    def publisher(request):
        nonlocal clock
        timeouts.append(request.timeout)
        if request.get_method() == "POST":
            clock = gem.RESPONSE_TIMEOUT - 1
            raise RemoteDisconnected("No response")
        if len(timeouts) == 3:
            clock = gem.RESPONSE_TIMEOUT
        return response(request, form("a" * 32).encode())

    calls, _ = transport(publisher)
    monkeypatch.setattr(gem, "monotonic", now)
    monkeypatch.setattr(public_http, "monotonic", now)
    monkeypatch.setattr(public_http, "sleep", pause)
    with pytest.raises(FetchError) as error:
        gem.submit_search("ventilator")

    assert error.value.error_code == "TIMEOUT"
    assert [req.get_method() for _, req in calls] == ["GET", "POST", "GET"]
    assert timeouts[2] == pytest.approx(1 - public_http.GEM_DISCONNECT_BACKOFF[0])


def test_search_disconnect_after_the_response_starts_does_not_reset(transport):
    class BrokenBody(BytesIO):
        def read1(self, _limit):
            raise ConnectionResetError("Response interrupted")

    def publisher(request):
        if request.get_method() == "GET":
            return response(request, form("a" * 32).encode())
        headers = Message()
        headers["Content-Type"] = "text/html"
        result = addinfourl(BrokenBody(), headers, request.full_url, code=200)
        result.msg = "Simulated response"
        return result

    calls, pauses = transport(publisher)
    with pytest.raises(FetchError) as error:
        gem.submit_search("ventilator")

    assert error.value.error_code == "NETWORK_ERROR"
    assert [req.get_method() for _, req in calls] == ["GET", "POST"]
    assert pauses == []


@pytest.mark.parametrize("refresh", [False, True])
@pytest.mark.parametrize(("failure", "expected", "delay"), [
    (429, "RATE_LIMITED", 71),
    (503, "RATE_LIMITED", 71),
    (403, "CAPTCHA_REQUIRED", 71),
    (401, "AUTH_REQUIRED", 71),
    (302, "REDIRECT_DISALLOWED", 71),
    (ssl.SSLCertVerificationError("Untrusted"), "TLS_VERIFICATION_FAILED", None),
])
def test_search_reset_respects_publisher_responses_and_tls(transport, refresh, failure, expected, delay):
    count = 0

    def publisher(request):
        nonlocal count
        count += 1
        if count == 1:
            return response(request, form("a" * 32).encode())
        if count == 2 and refresh:
            raise RemoteDisconnected("No response")
        if isinstance(failure, Exception):
            raise URLError(failure)
        return response(request, b'<input id="captcha">', code=failure, headers={"Retry-After": "71"})

    calls, pauses = transport(publisher)
    with pytest.raises(FetchError) as error:
        gem.submit_search("ventilator")

    assert error.value.error_code == expected
    assert error.value.retry_after_seconds == delay
    assert [req.get_method() for _, req in calls] == ["GET", "POST"] + (["GET"] if refresh else [])
    assert len(pauses) == int(refresh)


def test_unrelated_post_never_retries(transport):
    def publisher(_request):
        raise RemoteDisconnected("No response")

    calls, pauses = transport(publisher)
    with pytest.raises(FetchError) as error:
        gem.post_search(gem.build_opener(gem.HTTPSHandler()), {}, "token", gem.ADVANCED, gem.ADVANCED_SEARCH, {})

    assert error.value.error_code == "NETWORK_ERROR"
    assert [req.full_url for _, req in calls] == [gem.ADVANCED_SEARCH]
    assert pauses == []


@pytest.mark.parametrize("status", [200, 403, 503])
def test_challenge_always_stops_gem_and_retains_delay(transport, status):
    calls, pauses = transport(lambda request: response(
        request, b'<input id="captcha">', code=status, headers={"CF-Mitigated": " Challenge ", "Retry-After": "90"},
    ))
    with pytest.raises(FetchError) as caught:
        gem.public_search_session()
    error = caught.value
    assert (error.error_code, error.http_status, error.retry_after_seconds) == ("ACCESS_DENIED", status, 90)
    assert error.host_restriction and len(calls) == 1 and not pauses


@pytest.mark.parametrize("status,body,expected", [
    (200, b'<input id="captcha">', "CAPTCHA_REQUIRED"),
    (200, b"Please wait", "RATE_LIMITED"),
    (404, b'{"status":0,"code":404,"message":"No data found"}', "RATE_LIMITED"),
    (451, b"Restricted", "LEGAL_ACCESS_DENIED"),
])
def test_publisher_pause_and_legal_hold_stop_before_followup(transport, status, body, expected):
    calls, pauses = transport(lambda request: response(request, body, code=status, headers={"Retry-After": "90"}))
    with pytest.raises(FetchError) as caught:
        gem.post_search(gem.build_opener(gem.HTTPSHandler()), {}, "token", gem.ADVANCED, gem.ADVANCED_SEARCH, {})
    assert (caught.value.error_code, caught.value.retry_after_seconds) == (expected, 90)
    assert len(calls) == 1 and not pauses


def test_corrigendum_post_resets_session_on_disconnect_and_revalidates_form(monkeypatch, transport):
    from critical_app.adapters import gem_corrigenda

    monkeypatch.setattr(gem_corrigenda, "check_robots", lambda *_: None)
    corrigendum_markers = (
        "if(bidData.b_bid_type==1) getOtherDetails(id); "
        "/public-bid-other-details/ /bidding/bid/viewCorrigendum/ "
        "if(details.corrigendum) view_corrigendum_modal(id);"
    )
    attempts = 0

    def publisher(request):
        nonlocal attempts
        if request.get_method() == "GET":
            token = chr(ord("a") + attempts) * 32
            html = form(token) + f"<script>{corrigendum_markers}</script>"
            return response(request, html.encode(), headers={"Set-Cookie": f"session={token}; Path=/; Secure"})
        attempts += 1
        if attempts == 1:
            raise URLError(RemoteDisconnected("No response"))
        return response(
            request,
            b'{"status":1,"code":200,"response":{"corrigendum":false,"representation":false}}',
            content_type="application/json",
        )

    calls, pauses = transport(publisher)
    session = gem.public_search_session()
    details_url = gem_corrigenda.DETAILS + "10256127"

    body, _ = gem_corrigenda.post_action(session, details_url, "application/json")

    assert json.loads(body)["response"]["corrigendum"] is False
    assert [req.get_method() for _, req in calls] == ["GET", "POST", "GET", "POST"]
    assert [req.full_url for _, req in calls] == [gem.LISTING, details_url] * 2
    assert pauses == [public_http.GEM_DISCONNECT_BACKOFF[0]]
    assert calls[1][1].get_header("Connection") == "close"
    assert calls[3][1].get_header("Connection") == "close"
    assert parse_qs(calls[1][1].data.decode())[gem.CSRF_FIELD] == ["a" * 32]
    assert parse_qs(calls[3][1].data.decode())[gem.CSRF_FIELD] == ["b" * 32]
    assert session[3] == "b" * 32


def test_corrigendum_reset_stops_when_refreshed_form_loses_markers(monkeypatch, transport):
    from critical_app.adapters import gem_corrigenda

    monkeypatch.setattr(gem_corrigenda, "check_robots", lambda *_: None)
    corrigendum_markers = (
        "if(bidData.b_bid_type==1) getOtherDetails(id); "
        "/public-bid-other-details/ /bidding/bid/viewCorrigendum/ "
        "if(details.corrigendum) view_corrigendum_modal(id);"
    )
    gets = 0

    def publisher(request):
        nonlocal gets
        if request.get_method() == "GET":
            gets += 1
            token = chr(ord("a") + gets - 1) * 32
            suffix = f"<script>{corrigendum_markers}</script>" if gets == 1 else ""
            return response(request, (form(token) + suffix).encode())
        raise RemoteDisconnected("No response")

    calls, _ = transport(publisher)
    session = gem.public_search_session()

    with pytest.raises(FetchError) as error:
        gem_corrigenda.post_action(session, gem_corrigenda.DETAILS + "10256127", "application/json")

    assert error.value.error_code == "PARSE_ERROR"
    assert [req.get_method() for _, req in calls] == ["GET", "POST", "GET"]
