from hashlib import sha256
import json
from urllib.parse import parse_qs

import pytest

from critical_app import reverse_auction as auction
from critical_app.adapters import gem, gem_global as global_bids, gem_public_status as status
from critical_app.adapters.types import FetchError
from .test_gem import results, row


GLOBAL = "GEM/2026/B/7942368"
AUCTION = "GEM/2026/R/775309"
PARENT = "GEM/2026/B/7966330"
CANCELLED = "GEM/2026/B/7610104"


def global_row(**changes):
    data = row(b_id=[9784325], b_bid_number=[GLOBAL], b_bid_type=[1], b_is_inactive=[0], b_status=[1],
               qtr_dir=["AugQ326"], b_is_new_upload=[3], ba_is_global_tendering=[1],
               final_start_date_sort=["2026-09-24T11:18:39Z"], final_end_date_sort=["2026-12-03T15:00:00Z"])
    return {**data, **changes}


def auction_row(**changes):
    data = row(b_id=[10202852], b_id_parent=[9812144], b_bid_number=[AUCTION], b_bid_number_parent=[PARENT],
               b_bid_type=[2], b_eval_type=[0], ba_is_single_packet=[0], b_status=[1],
               b_is_inactive=[0], b_buyer_status=[2],
               final_start_date_sort=["2026-11-24T11:00:00Z"], final_end_date_sort=["2026-11-25T12:19:43Z"])
    return {**data, **changes}


def result_html():
    return (f'<div id="collapseOne"><div><p><a href="/showradocumentPdf/10202852">'
            f'RA Number: <span><b>{AUCTION}</b></span></a></p>'
            '<p><strong>RA Status:</strong> <span>Active</span></p>'
            '<p><strong>RA Start Date / Time:</strong> <span>24-11-2026 11:00:00</span></p>'
            '<p><strong>RA End Date / Time:</strong> <span>25-11-2026 12:19:43</span></p></div></div>')


def test_global_exact_card_keeps_printed_indian_clock_and_has_no_legal_clearance(monkeypatch):
    blob = results([global_row()]).encode()
    monkeypatch.setattr(global_bids, "submit", lambda number, *, reference: blob)
    notices, digest = global_bids.check_ongoing(GLOBAL)
    notice, = notices
    assert notice["url"] == global_bids.ORIGIN + "/showbidDocument/9784325/AugQ326/3"
    fields = {entry["field"]: entry["value"] for entry in notice["legal_evidence"]}
    assert fields == {"gte_listing_status": "Ongoing Bids", "gte_listed_start": "2026-09-24 11:18 IST",
                      "gte_listed_end": "2026-12-03 15:00 IST"}
    assert digest == sha256(blob).hexdigest()
    assert all(entry["url"] == global_bids.LISTING and entry["digest"] == digest for entry in notice["legal_evidence"])


@pytest.mark.parametrize("data", [
    [global_row(ba_is_global_tendering=[0])], [global_row(b_status=[3])], [global_row(b_bid_number=[GLOBAL, PARENT])],
    [global_row(b_bid_number=[PARENT])], [global_row(), global_row()], [global_row(b_is_inactive=[1])],
    [global_row(qtr_dir=["AugQ326", "NovQ426"])], [global_row(final_end_date_sort=["2026-09-20T15:00:00Z"])],
])
def test_global_wrong_identity_status_or_window_cannot_create_evidence(monkeypatch, data):
    monkeypatch.setattr(global_bids, "submit", lambda *args, **kwargs: results(data).encode())
    assert global_bids.check_ongoing(GLOBAL)[0] == []


def test_exact_search_stops_on_unoffered_filter_before_post(monkeypatch):
    monkeypatch.setattr(gem, "check_robots", lambda *args: None)
    monkeypatch.setattr(gem, "public_search_session", lambda: (object(), {}, "<p>GeM</p>", "token"))
    monkeypatch.setattr(gem, "request_body", lambda *args, **kwargs: pytest.fail("Unverified form submitted"))
    with pytest.raises(FetchError, match="exact search"):
        status.check_cancellation(CANCELLED)


def test_public_cancellation_requires_unique_cancelled_card_and_never_sets_a_successor(monkeypatch):
    data = row(b_bid_number=[CANCELLED], b_bid_type=[1], b_status=[3], b_id=[9407843])
    monkeypatch.setattr(status, "standard_row", lambda *args: (data, "b"*64))
    notices, _ = status.check_cancellation(CANCELLED)
    notice, = notices
    assert notice["url"] == gem.ORIGIN + "/showbidDocument/9407843"
    assert [(item["field"], item["value"]) for item in notice["legal_evidence"]] == [
        ("gem_cancelled_status", "Bid Cancelled")]
    data["b_status"] = [1]
    assert status.check_cancellation(CANCELLED)[0] == []
    with pytest.raises(FetchError):
        status.check_cancellation("A similar second call")


def test_public_form_only_submits_exact_reviewed_filters(monkeypatch):
    payload = status.search_payload(reference=CANCELLED, mode="cancelled_bids")
    captured = {}

    def capture(opener, request, allowed, *, empty_404):
        captured.update(url=request.full_url, fields=parse_qs(request.data.decode(), keep_blank_values=True),
                        referer=request.get_header("Referer"), empty_404=empty_404)
        return b"body"

    monkeypatch.setattr(gem, "request_body", capture)
    status.post_form(object(), {}, gem.LISTING, gem.SEARCH, gem.ORIGIN, gem.CSRF_FIELD, "test", payload)
    assert captured["url"] == gem.SEARCH and captured["referer"] == gem.LISTING
    submitted = json.loads(captured["fields"]["payload"][0])
    assert submitted["param"] == {"searchBid": CANCELLED, "searchType": "exact"}
    assert submitted["filter"]["bidStatusType"] == "cancelled_bids"
    assert submitted["filter"]["sort"] == "Bid-Start-Date-Latest"
    assert "page" not in submitted
    assert captured["empty_404"] is gem.is_empty_advanced_result


def test_auction_card_result_and_parent_have_separate_provenance(monkeypatch):
    blob = result_html().encode()
    monkeypatch.setattr(status, "standard_row", lambda *args: (auction_row(), "a"*64))
    checked = []
    monkeypatch.setattr(gem, "check_robots", lambda *args: checked.append(args))
    monkeypatch.setattr(auction, "public_get", lambda *args, **kwargs: blob)
    notices, _ = auction.check_result(AUCTION, include_parent=False)
    notice, = notices
    result_url = gem.ORIGIN + "/bidding/bid/getBidResultView/10202852"
    assert checked == [(result_url, gem.ROBOTS)]
    assert notice["parent_reference"] == PARENT
    fields = {item["field"]: item for item in notice["legal_evidence"]}
    assert {key: item["value"] for key, item in fields.items()} == {
        "ra_parent_bid_reference": PARENT, "ra_evaluation_stage": "Financial Evaluation",
        "ra_portal_status": "Active", "ra_result_start": "24-11-2026 11:00:00",
        "ra_result_end": "25-11-2026 12:19:43",
    }
    assert fields["ra_result_end"]["url"] == result_url
    assert fields["ra_result_end"]["digest"] == sha256(blob).hexdigest()
    assert fields["ra_evaluation_stage"]["digest"] == "a"*64


@pytest.mark.parametrize("before,after", [
    (AUCTION, "GEM/2026/R/775808"), ("10202852", "10206177"), ("12:19:43", "11:00:00"),
    ("RA Status:", "Unrelated Status:"), ("</span></p></div></div>", "</span></p><p>RA Status: Active</p></div></div>"),
])
def test_result_mismatch_or_ambiguity_is_refused(before, after):
    with pytest.raises(FetchError):
        auction.result_fields(result_html().replace(before, after).encode(), AUCTION, "10202852", auction_row(), "url")


def test_scheduled_or_unmatched_auction_does_not_go_to_another_result(monkeypatch):
    altered = auction_row(b_eval_type=[1])
    monkeypatch.setattr(status, "standard_row", lambda *args: (altered, "c"*64))
    monkeypatch.setattr(gem, "check_robots", lambda *args: pytest.fail("Unpublished result route attempted"))
    assert auction.check_result(AUCTION, include_parent=False)[0] == []


def test_parent_qualification_needs_matching_parent_identity_rule_and_complete_exceptions():
    clause = " ".join((auction.PARENT_CONDITION, *auction.H1_EXCEPTIONS))
    sections = [("Page 1", f"Bid Number: {PARENT}"), ("Page 2", "RA Qualiﬁcation Rule\nH1-Highest Priced Bid Elimination"),
                ("Page 5", f"8. {clause}")]
    proof = auction.parent_rule(sections, PARENT, "parent-url", "d"*64)
    assert proof["location"] == "Page 5" and proof["url"] == "parent-url"
    assert proof["field"] == "ra_participation_rule"
    assert auction.parent_rule(sections, "GEM/2026/B/7991814", "parent-url", "d"*64) is None
    assert auction.parent_rule(sections[:2] + [("Page 5", auction.PARENT_CONDITION)], PARENT, "url", "d"*64) is None
    assert auction.parent_rule(sections + [sections[-1]], PARENT, "url", "d"*64) is None
