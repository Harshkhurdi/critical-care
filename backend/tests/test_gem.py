from email.message import Message
from datetime import date
from hashlib import sha256
from io import BytesIO
import json
from urllib.error import HTTPError
from urllib.parse import parse_qs
from urllib.request import Request

import pytest

from critical_app.adapters import ADAPTERS, FetchError, PageSpec
from critical_app.adapters import gem


def row(**changes):
    return {
        "b_id": [123456789],
        "b_bid_number": ["GEM/2026/B/9876543"],
        "b_bid_type": [1],
        "b_category_name": ["Specific ventilator item text"],
        "final_start_date_sort": ["2026-11-23T10:00:00Z"],
        "final_end_date_sort": ["2026-11-26T08:00:00Z"],
        "extra_session_value": "Ignored response detail",
        **changes,
    }


def results(rows, *, total=None, start=0, status=1, code=200):
    return json.dumps({
        "status": status,
        "code": code,
        "response": {"response": {"numFound": len(rows) if total is None else total, "start": start, "docs": rows}},
    })


def test_gem_stores_facts_and_derived_equipment_matches_only():
    bid, auction, generic = gem.parse_listing(results([
        row(),
        row(b_id=[2], b_bid_number=["GEM/2026/R/1234"], b_bid_type=[2], b_eval_type=[1],
            b_category_name=["Custom Bid"], bbt_title=["Syringe pump"]),
        row(b_id=[3], b_bid_number=["GEM/2026/B/3456"], b_category_name=["Brooms"]),
    ]))
    assert bid == {
        "key": gem.stable_hash("gem-bid", "GEM/2026/B/9876543"),
        "reference": "GEM/2026/B/9876543",
        "url": f"{gem.ORIGIN}/showbidDocument/123456789",
        "categories": ["VENTILATORS"],
        "listed_start_date": "2026-11-23",
        "listed_end_date": "2026-11-26",
        "source_start_timestamp": "2026-11-23T10:00:00Z",
        "source_end_timestamp": "2026-11-26T08:00:00Z",
    }
    assert auction["url"] == f"{gem.ORIGIN}/list-ra-schedules/2"
    assert auction["categories"] == ["INFUSION_PUMPS"]
    assert generic["categories"] == []


def test_gem_preserves_timestamp_and_displayed_calendar_date_separately():
    timestamp = "2026-11-26T01:30:00+05:30"
    notice, = gem.parse_listing(results([row(final_end_date_sort=[timestamp])]))
    assert notice["listed_end_date"] == "2026-11-25"
    assert notice["source_end_timestamp"] == timestamp
    assert "deadline" not in notice


@pytest.mark.parametrize("body", [
    results([], total=5),
    results([], status=0),
    results([], status=True),
    results([], code=404),
    results([], start=10),
    results([{}]),
    results([row(b_id=["../outside"])]),
    "<p>Upstream service failed</p>",
])
def test_gem_rejects_errors_and_incomplete_pages(body):
    with pytest.raises(ValueError):
        gem.parse_listing(body)


def test_gem_accepts_explicit_zero_and_first_ten_of_larger_search():
    assert gem.parse_listing(results([])) == []
    assert len(gem.parse_listing(results([row()] * 10, total=74))) == 10


def test_gem_requires_expected_offset_and_count_for_later_pages():
    notices, total = gem.parse_result_page(results([row()] * 3, total=23, start=20), 3)
    assert len(notices) == 3
    assert total == 23
    for body in (results([row()] * 3, total=23, start=0), results([row()] * 2, total=23, start=20)):
        with pytest.raises(ValueError):
            gem.parse_result_page(body, 3)
    assert gem.parse_result_page(results([], total=19, start=20), 3) == ([], 19)


def test_gem_discovery_uses_visible_evidence_for_aliases_and_generic_bundles():
    texts = ['Multipara Monitor', 'Mobile C–arm', 'AED with pads', 'Volumetric infusion workstation',
             'BOQ for procurement of ICU equipment', 'Office chairs']
    notices = gem.parse_listing(results([row(b_category_name=['Custom Bid'], bbt_title=[value]) for value in texts]))
    assert [notice['categories'] for notice in notices] == [
        ['PATIENT_MONITORS'], ['C_ARM'], ['DEFIBRILLATORS'], ['INFUSION_PUMPS'], [], [],
    ]
    assert notices[-2]['potential_medical'] is True
    assert all('potential_medical' not in notice for notice in notices[:4] + notices[-1:])


def test_deep_geM_discovers_bounded_pages_from_live_count(monkeypatch):
    monkeypatch.setenv('CRITICALCARE_GEM_DEEP_PAGE_CAP', '3')
    adapter = gem.GeMAdapter()
    calls = []
    monkeypatch.setattr(gem, 'check_robots', lambda *_: None)

    def submit(term, ordinal=None):
        calls.append((term, ordinal))
        start = 10 * ((ordinal or 1) - 1)
        return results([row()] * 10, total=83, start=start).encode()

    monkeypatch.setattr(gem, 'submit_search', submit)
    quick = adapter.fetch(adapter.plan()[0])
    first = adapter.fetch(adapter.plan_deep()[0])
    assert calls == [('ventilator', None), ('ventilator', 1)]
    assert quick.reported_results == first.reported_results == 83
    assert quick.followups == ()
    assert 'first 1 result' in quick.scope_limit
    assert first.page.key == 'deep:gem-ventilators:cap3:1'
    assert [page.key for page in first.followups] == ['deep:gem-ventilators:cap3:2', 'deep:gem-ventilators:cap3:3']
    assert 'first 3 result' in first.scope_limit
    assert max(page.number for page in adapter.plan_deep()) < first.followups[0].number
    monkeypatch.setenv('CRITICALCARE_GEM_DEEP_PAGE_CAP', '1')
    second = gem.GeMAdapter().fetch(first.followups[0])
    assert second.followups == first.followups[1:]
    assert 'first 3 result' in second.scope_limit
    assert calls[-1] == ('ventilator', 2)
    last = adapter.fetch(first.followups[1])
    assert last.followups == ()
    bad = PageSpec('deep:gem-ventilators:21', 2101, gem.LISTING)
    with pytest.raises(FetchError, match='outside the verified GeM searches'):
        adapter.fetch(bad)


@pytest.mark.parametrize('cap', ['0', '-1', '21', 'text'])
def test_deep_gem_rejects_invalid_configured_page_cap(monkeypatch, cap):
    monkeypatch.setenv('CRITICALCARE_GEM_DEEP_PAGE_CAP', cap)
    with pytest.raises(ValueError, match='CRITICALCARE_GEM_DEEP_PAGE_CAP'):
        gem.GeMAdapter()


def test_gem_only_uses_verified_keywords_and_checks_both_robot_paths(monkeypatch):
    adapter = ADAPTERS["gem"]
    assert len(adapter.plan()) == 5
    planned = adapter.plan()[0]
    calls = []
    body = results([row()]).encode()
    monkeypatch.setattr(gem, "check_robots", lambda url, robots: calls.append((url, robots)))
    monkeypatch.setattr(gem, "submit_search", lambda term: calls.append(term) or body)

    with pytest.raises(FetchError) as error:
        adapter.fetch(PageSpec(planned.key, planned.number, "https://example.test/"))
    assert error.value.error_code == "UNSUPPORTED_PAGE"
    assert not calls

    fetched = adapter.fetch(planned)
    assert calls == [(gem.LISTING, gem.ROBOTS), (gem.SEARCH, gem.ROBOTS), "ventilator"]
    assert fetched.content_fingerprint == sha256(body).hexdigest()
    assert fetched.byte_length == len(body)
    assert fetched.page == planned


def test_gem_never_submits_when_search_path_is_disallowed(monkeypatch):
    def check(url, robots):
        if url == gem.SEARCH:
            raise FetchError("ROBOTS_DISALLOWED", "Test disallow")

    monkeypatch.setattr(gem, "check_robots", check)
    monkeypatch.setattr(gem, "submit_search", lambda term: pytest.fail("Unexpected request"))
    adapter = ADAPTERS["gem"]
    with pytest.raises(FetchError) as error:
        adapter.fetch(adapter.plan()[0])
    assert error.value.error_code == "ROBOTS_DISALLOWED"


@pytest.mark.parametrize('page_number', [None, 1, 3])
def test_gem_submits_public_controls_in_one_ephemeral_session(monkeypatch, page_number):
    token = "a" * 32
    html = f'''
    <input type="search" id="searchBid">
    <button id="searchBidRA">Search</button>
    <input type="checkbox" id="ongoing_bids">
    <input type="hidden" id="cname" value="{gem.CSRF_FIELD}">
    <input type="hidden" id="chash" value="{token}">
    <script>
    window.filter['bidStatusType'] = "ongoing_bids";
    const endpoint = "{gem.SEARCH}";
    const parameters = {{"{gem.CSRF_FIELD}": "{token}"}};
    if (page) {{ postdata['page'] = page; }}
    const pager = {{ onPageClick: function (pageNumber) {{ loadBids(pageNumber); }} }};
    </script>
    '''.encode()
    calls = []

    def request(opener, request, content_types, **options):
        calls.append((opener, request, content_types))
        return html if request.get_method() == "GET" else b"response"

    monkeypatch.setattr(gem, "request_body", request)
    assert gem.submit_search("C Arm", page_number) == b"response"
    get, post = calls
    assert get[0] is post[0]
    assert get[1].full_url == gem.LISTING
    assert post[1].full_url == gem.SEARCH
    assert post[1].get_method() == "POST"
    assert post[1].get_header("Referer") == gem.LISTING
    fields = parse_qs(post[1].data.decode())
    assert fields[gem.CSRF_FIELD] == [token]
    expected = {
        "param": {"searchBid": "C Arm", "searchType": "fullText"},
        "filter": {
            "bidStatusType": "ongoing_bids", "byType": "all", "highBidValue": "",
            "byEndDate": {"from": "", "to": ""}, "sort": "Bid-End-Date-Oldest",
        },
    }
    if page_number == 3:
        expected['page'] = 3
    assert json.loads(fields["payload"][0]) == expected


def test_gem_deep_fails_closed_if_public_pagination_changes(monkeypatch):
    calls = []
    monkeypatch.setattr(gem, 'search_token', lambda html: 'a' * 32)
    monkeypatch.setattr(gem, 'request_body', lambda opener, request, allowed: calls.append(request.get_method()) or b'')
    with pytest.raises(FetchError, match='no longer exposes the verified result page controls'):
        gem.submit_search('ventilator', 2)
    assert calls == ['GET']


def test_uttarakhand_consignee_windows_preserve_existing_checkpoints():
    adapter = gem.GeMAdapter()
    first_day = date(2026, 12, 2)
    pages = adapter.plan_comprehensive(first_day)
    for key, option in (("almora", "ALMORA"), ("nainital", "NAINITAL")):
        first_page = next(page for page in pages if page.key.startswith(f"deep:regional-{key}:w0:"))
        query, window, start, end, ordinal = adapter.regional_position(first_page)
        assert (window, start, end, ordinal) == (0, first_day, date(2026, 12, 4), 1)
        assert gem.advanced_payload(query, start.isoformat(), end.isoformat(), ordinal)["city_name_con"] == option
        assert query.parent == "UTTARAKHAND"
    assert next(page for page in pages if page.key.startswith("deep:regional-dehradun:w0:")).number == 1024


def test_ongoing_status_uses_the_public_exact_id_control(monkeypatch):
    from critical_app.adapters.gem_public_status import ongoing_response

    reference = "GEM/2026/B/8315522"
    html = """
    <button id="searchBidRA">Search</button>
    searchType('exact')
    window.param['searchType'] = type
    window.param['searchBid'] = searchparam
    bidStatusTypeFilter('ongoing_bids')
    postdata['param'] = window.param
    postdata['filter'] = window.filter
    end_date_js = new Date(bidData.final_end_date_sort)
    end_date_js.getUTCDate() end_date_js.getUTCMonth() end_date_js.getUTCFullYear()
    end_date_js.toLocaleTimeString('en-IN', {timeZone: 'UTC'})
    """
    calls = []
    monkeypatch.setattr(gem, "post_search", lambda *args: calls.append(args[-1]) or b"result")

    assert ongoing_response(reference, (object(), {}, html, "token")) == b"result"
    assert calls[0]["param"] == {"searchBid": reference, "searchType": "exact"}
    assert calls[0]["filter"]["bidStatusType"] == "ongoing_bids"
    with pytest.raises(FetchError, match="public exact search"):
        ongoing_response(reference, (object(), {}, html.replace("searchType('exact')", ""), "token"))


def test_gem_stops_on_rate_limit_without_retrying():
    headers = Message()
    headers["Retry-After"] = "61"

    class LimitedOpener:
        def open(self, request, timeout):
            raise HTTPError(request.full_url, 429, "Rate Limit", headers, BytesIO())

    with pytest.raises(FetchError) as error:
        gem.request_body(LimitedOpener(), Request(gem.SEARCH), {"text/html"})
    assert error.value.error_code == "RATE_LIMITED"
    assert error.value.http_status == 429
    assert error.value.retry_after_seconds == 61
