from datetime import date, timedelta
from email.message import Message
from io import BytesIO
import json
from urllib.error import HTTPError
from urllib.parse import parse_qs
from urllib.request import Request

import pytest

from critical_app.adapters import gem
from critical_app.adapters.types import FetchError, PageSpec
from tests.test_gem import results, row


def test_regional_search_checkpoints_remain_independent_of_clock_and_old_cap(monkeypatch):
    start = date(2026, 11, 25)
    adapter = gem.GeMAdapter()
    plans = adapter.plan_comprehensive(start)
    assert len(set(page.number for page in plans)) == len(plans)
    assert len(set(page.key for page in plans)) == len(plans)
    assert all(adapter.accepts_page(page) for page in plans)
    first = plans[0]
    assert first.url == gem.ADVANCED
    query, window, begin, end, ordinal = adapter.regional_position(first)
    assert (query.key, window, begin, end, ordinal) == ("icu-ventilators-v2", 0, start, start + timedelta(days=29), 1)
    calls = []

    def search(selected, start, until, page):
        calls.append((selected, start, until, page))
        return results([row()] * (7 if page == 24 else 10), total=237, start=10*(page-1)).encode()

    monkeypatch.setattr(gem, "submit_advanced", search)
    monkeypatch.setenv("CRITICALCARE_GEM_DEEP_PAGE_CAP", "1")
    resumed = gem.GeMAdapter()
    saved = first
    for number in range(1, 25):
        fetched = resumed.fetch(saved)
        assert fetched.scope_limit is None
        assert fetched.reported_results == 237
        if number < 24:
            saved, = fetched.followups
            assert resumed.accepts_page(saved)
        else:
            assert fetched.followups == ()
    assert [call[3] for call in calls] == list(range(1, 25))
    assert all((selected, from_day, to_day) == (query, begin, end) for selected, from_day, to_day, _ in calls)


def test_regional_invalid_saved_identity_or_window_makes_no_requests(monkeypatch):
    adapter = gem.GeMAdapter()
    page = adapter.plan_comprehensive(date(2026, 11, 25))[0]
    monkeypatch.setattr(gem, "submit_advanced", lambda *_: pytest.fail("Unexpected request"))
    for modified in (
        PageSpec(page.key, page.number + 1, page.url),
        PageSpec(page.key, page.number, gem.LISTING),
        PageSpec(page.key.replace("2026-11-25", "2026-11-26"), page.number, page.url),
        PageSpec(page.key.replace("2026-12-24", "2026-13-32"), page.number, page.url),
        PageSpec(page.key.replace(":w0:", ":w8:"), page.number, page.url),
        PageSpec(page.key.replace("icu-ventilators-v2", "other-buyer"), page.number, page.url),
    ):
        assert not adapter.accepts_page(modified)
        with pytest.raises(FetchError, match="outside the verified"):
            adapter.fetch(modified)


def test_region_queries_keep_buyer_and_consignee_separate_and_partition_dates():
    adapter = gem.GeMAdapter()
    start = date(2026, 11, 25)
    positions = [adapter.regional_position(p) for p in adapter.plan_comprehensive(start)]
    windows = [(begin, end) for query, _, begin, end, _ in positions if query.key == "samba"]
    assert windows == [(start, date(2026, 11, 27)), (date(2026, 11, 28), date(2026, 12, 1)),
                       (date(2026, 12, 2), date(2026, 12, 8)), (date(2026, 12, 9), date(2026, 12, 15)),
                       (date(2026, 12, 16), date(2026, 12, 24))]
    for key, expected in [
        ("samba", {"searchType": "con", "state_name_con": "JAMMU & KASHMIR", "city_name_con": "Samba",
                   "bidEndFromCon": "2026-11-25", "bidEndToCon": "2026-11-27"}),
        ("jk-medical-supplies", {"searchType": "ministry-search", "ministry": "", "buyerState": "JAMMU & KASHMIR",
                                "organization": "JK Medical Supplies Corporation", "department": "",
                                "bidEndFromMin": "2026-11-25", "bidEndToMin": "2026-12-24"}),
        ("pgimer-chandigarh", {"searchType": "ministry-search", "ministry": gem.HEALTH_MINISTRY, "buyerState": "",
                               "organization": "Post Graduate Institute of Medical Education and Research Chandigarh",
                               "department": "", "bidEndFromMin": "2026-11-25", "bidEndToMin": "2026-12-24"}),
    ]:
        query, _, begin, end, ordinal = next(p for p in positions if p[0].key == key)
        assert gem.advanced_payload(query, begin.isoformat(), end.isoformat(), ordinal) == {**expected, "page": 1}


def test_advanced_search_submits_only_when_live_controls_match(monkeypatch):
    token = "a" * 32
    query = gem.REGIONAL_QUERIES[0]
    html = f"""
    <select id="categorybid"><option value="{query.value}">ICU Ventilators (V2)</option></select>
    <a onclick="searchBid('bidNumber')">Search</a>
    <script>
    var form = {{dateFormat: 'yy-mm-dd'}};
    payload['category'] = document.getElementById("categorybid").value;
    payload['bidNumber'] = document.getElementById("bno").value;
    payload['bidEndFrom'] = document.getElementById("from_date_bid").value;
    payload['bidEndTo'] = document.getElementById("to_date_bid").value;
    payload['page'] = window.currentPage;
    var pager = {{onPageClick: function(pageNumber) {{window.currentPage = pageNumber; loadBids(payload)}}}};
    $.ajax({{url: '{gem.ADVANCED_SEARCH}', data: {{'{gem.CSRF_FIELD}': '{token}'}}}});
    </script>
    """
    requests = []
    robots = []
    monkeypatch.setattr(gem, "check_robots", lambda url, source: robots.append((url, source)))
    monkeypatch.setattr(gem, "request_body", lambda op, req, _: requests.append(req) or
                        (html.encode() if req.get_method() == "GET" else b"result"))
    start, end = date(2026, 11, 25), date(2026, 12, 24)
    assert gem.submit_advanced(query, start, end, 2) == b"result"
    assert robots == [(gem.ADVANCED, gem.ROBOTS), (gem.ADVANCED_SEARCH, gem.ROBOTS)]
    get, post = requests
    assert (get.full_url, post.full_url, post.get_header("Referer")) == (gem.ADVANCED, gem.ADVANCED_SEARCH, gem.ADVANCED)
    body = parse_qs(post.data.decode())
    assert body[gem.CSRF_FIELD] == [token]
    assert json.loads(body["payload"][0]) == {"searchType": "bidNumber", "bidNumber": "", "category": query.value,
                                             "bidEndFrom": "2026-11-25", "bidEndTo": "2026-12-24", "page": 2}
    html = html.replace(query.value, "changed-category")
    with pytest.raises(FetchError, match="no longer offers"):
        gem.submit_advanced(query, start, end, 2)
    assert requests[-1].get_method() == "GET"


def test_advanced_only_recognizes_the_public_empty_response(monkeypatch):
    empty = json.dumps({"status": 0, "code": 404, "message": "No data found"}).encode()
    headers = Message()
    headers["Content-Type"] = "application/json"
    current_body = empty

    class Opener:
        def open(self, request, timeout):
            raise HTTPError(request.full_url, 404, "Not Found", headers, BytesIO(current_body))

    req = Request(gem.ADVANCED_SEARCH, data=b"form")
    assert gem.request_body(Opener(), req, {"application/json"}) == empty
    current_body = b"<p>Route not found</p>"
    with pytest.raises(FetchError) as exc:
        gem.request_body(Opener(), req, {"application/json"})
    assert exc.value.error_code == "HTTP_ERROR"
    adapter = gem.GeMAdapter()
    first = adapter.plan_comprehensive(date(2026, 11, 25))[0]
    monkeypatch.setattr(gem, "submit_advanced", lambda *_: empty)
    assert adapter.fetch(first).reported_results == 0
    query, window, begin, end, _ = adapter.regional_position(first)
    with pytest.raises(FetchError) as exc:
        adapter.fetch(adapter.regional_page(query, window, begin, end, 2))
    assert exc.value.error_code == "RESULT_SET_CHANGED"
    monkeypatch.setattr(gem, "submit_advanced", lambda *_: results([row(final_end_date_sort=["2027-01-01T10:00:00Z"])]).encode())
    with pytest.raises(FetchError) as exc:
        adapter.fetch(first)
    assert exc.value.error_code == "PARSE_ERROR"


def test_central_aiims_results_survive_but_cancelled_rows_cannot_confirm_open():
    record = row(bbt_title=["ICU ventilators for AIIMS Vijaypur Jammu"], b_status=[3])
    notices = gem.parse_listing(results([record]))
    assert notices[0]["categories"] == ["VENTILATORS"]
    assert "region" not in notices[0]
    assert gem.parse_result_page(results([record]), 1, include_portal_identity=True)[0] == []
