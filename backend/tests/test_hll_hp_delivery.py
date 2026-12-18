from collections import Counter
from datetime import datetime, timedelta, timezone
import json
from uuid import uuid4

from alembic import command
from alembic.config import Config
import pytest
from sqlalchemy import text

from critical_app import auto_verify as worker
from critical_app import auto_verify_sources as sources
from critical_app import scans_worker
from critical_app.adapters import hll, public_http
from critical_app.adapters.hll import HOST as HLL_HOST, PAGES as HLL_PAGES, HLLAdapter
from critical_app.adapters.types import FetchedPage, FetchError
from critical_app.auto_verify_sources import (
    AUTOMATIC_SOURCES,
    HLL_LISTING,
    HLL_LISTINGS,
    INSTITUTION_LISTINGS,
    fetch_listing,
)
from critical_app.database import database_engine
from critical_app.hll_hp_delivery import (
    HLL_HP_ATC,
    HLL_HP_ATC_URL,
    HLL_HP_BOQ,
    HLL_HP_ISSUER_MIRROR,
    HLL_HP_ORIGINAL,
    HLL_HP_ORIGINAL_URL,
    HLL_HP_PORTAL_CONSIGNEE,
    HLL_HP_REFERENCE,
    HLL_HP_SPECIFICATIONS,
    hll_hp_purchase,
)
from critical_app.portal_route_policy import LEGACY_HLL_HOLD_PAGE_KEY
from critical_app.scans import start_scan, transaction as scan_transaction
from tests.test_auto_verify import pdf, run_to_finish
from tests.test_foundation import migrate, test_schema


@pytest.fixture(autouse=True)
def no_publisher_requests(monkeypatch):
    def unexpected_request(url, **_):
        pytest.fail(f"Unexpected live publisher request: {url}")

    monkeypatch.setattr(public_http, "request_public_page", unexpected_request)


def original():
    return {
        "fields": {"bid_reference": {"value": HLL_HP_REFERENCE, "location": "Page 1"}},
        "items": [{"description": "Infusion Pump", "category": "INFUSION_PUMPS", "quantity": None}],
        "destinations": [{"address": HLL_HP_PORTAL_CONSIGNEE, "quantity": 25, "location": "Page 8"}],
    }


def test_issued_hll_schedule_allocation_and_intermediate_consignee():
    findings = original()
    resolved = hll_hp_purchase(
        findings, reference=HLL_HP_REFERENCE, original_digest=HLL_HP_ORIGINAL,
        specifications=HLL_HP_SPECIFICATIONS,
    )
    assert findings == original()
    assert resolved["fields"]["gem_administrative_consignee"]["value"] == HLL_HP_PORTAL_CONSIGNEE
    assert resolved["package_base"] == {"items": findings["items"], "destinations": findings["destinations"]}
    assert resolved["matched_purchase_specifications"] == HLL_HP_SPECIFICATIONS

    purchased = {line["description"]: line for line in resolved["items"]}
    assert len(purchased) == 9
    assert "Central Monitoring System" not in purchased
    assert all(line["unit"] == "pieces" for line in purchased.values())

    allocation = Counter()
    totals = Counter()
    for destination in resolved["destinations"]:
        name = destination["item_description"]
        assert destination["geography"]["region_key"] == "himachal-pradesh"
        assert destination["state"] == "Himachal Pradesh"
        assert destination["quantity"] > 0
        assert destination["evidence_url"] == HLL_HP_ATC_URL and destination["evidence_digest"] == HLL_HP_ATC
        assert "Page 64" in destination["location"] and "Page 22" in destination["item_location"]
        assert destination["item_declared_quantity"] == purchased[name]["quantity"]
        allocation[purchased[name]["category"], destination["consignee_name"]] += destination["quantity"]
        totals[name] += destination["quantity"]

    assert dict(totals) == {name: item["quantity"] for name, item in purchased.items()}
    assert dict(allocation) == {
        ("INFUSION_PUMPS", "KNH Shimla"): 10, ("INFUSION_PUMPS", "CH Sunder Nagar"): 30,
        ("INFUSION_PUMPS", "CH Nurpur"): 15,
        ("DEFIBRILLATORS", "KNH Shimla"): 3, ("DEFIBRILLATORS", "CH Sunder Nagar"): 3,
        ("DEFIBRILLATORS", "RH Una"): 1, ("DEFIBRILLATORS", "CH Nurpur"): 3,
        ("PATIENT_MONITORS", "KNH Shimla"): 22, ("PATIENT_MONITORS", "CH Sunder Nagar"): 26,
        ("PATIENT_MONITORS", "RH Una"): 6, ("PATIENT_MONITORS", "CH Nurpur"): 45,
    }


@pytest.mark.parametrize("overrides", (
    {"reference": "GEM/2026/B/8315523"},
    {"original_digest": "0" * 64},
    {"specifications": {HLL_HP_ATC_URL: HLL_HP_ATC}},
    {"specifications": {**HLL_HP_SPECIFICATIONS, HLL_HP_ATC_URL: HLL_HP_BOQ}},
    {"specifications": {**HLL_HP_SPECIFICATIONS, "https://example.invalid/file.csv": HLL_HP_BOQ}},
))
def test_both_exact_parent_links_and_original_are_required(overrides):
    context = {"reference": HLL_HP_REFERENCE, "original_digest": HLL_HP_ORIGINAL,
               "specifications": HLL_HP_SPECIFICATIONS, **overrides}
    assert hll_hp_purchase(original(), **context) is None


def test_independent_original_extract_must_have_the_exact_bid_identity():
    findings = original()
    findings["fields"]["bid_reference"]["value"] = "GEM/2026/B/8315523"
    assert hll_hp_purchase(findings, reference=HLL_HP_REFERENCE, original_digest=HLL_HP_ORIGINAL,
                           specifications=HLL_HP_SPECIFICATIONS) is None


def _hll_table(header, rows):
    return '<table class="table_general"><tr>' + "".join(f"<th>{c}</th>" for c in header) + "</tr>" + "".join(
        "<tr>" + "".join(f"<td>{c}</td>" for c in row) + "</tr>" for row in rows
    ) + "</table>"


def _hll_detail_html(title, reference, docs, *, tender_id="12601", closing="09-12-2099 05:00 PM"):
    return (
        _hll_table(("Basic Details",), (("Tender ID:", tender_id), ("Tender Title:", title),
                                        ("Tender Reference Number:", reference)))
        + _hll_table(("Dates:",), (("Bid Submission Closing Date", closing),
                                   ("Bid Opening Date", "10-12-2099 05:00 PM")))
        + _hll_table(("Documents",), docs)
    )


def _seed_hll_tender(*, reference=HLL_HP_REFERENCE, listing_url=HLL_LISTING, file_url=HLL_HP_ISSUER_MIRROR,
                     legal_change=True):
    with database_engine().begin() as conn:
        conn.execute(text("""
            INSERT INTO sources(key,name,url) VALUES
                ('hll','HLL Lifecare',:hll),
                ('gem','GeM All Bids',:gem)
            ON CONFLICT (key) DO NOTHING
        """), {"hll": HLL_LISTING, "gem": worker.gem.LISTING})
        tid = conn.scalar(text("""
            INSERT INTO tenders(identity_namespace,official_id,title,source_key,url)
            VALUES ('gem:issuer-id:' || :ref,:ref,'HLL Himachal Pradesh Equipment Package','hll',:url)
            RETURNING id
        """), {"ref": reference, "url": file_url})
        notice = {"key": "hll-known", "reference": reference, "url": file_url, "linked_notices": []}
        conn.execute(text("""
            INSERT INTO source_observations
                (source_key,listing_url,observation_key,payload,content_hash,tender_id,legal_change_at)
            VALUES ('hll',:listing,'hll-known',CAST(:payload AS jsonb),'hll-obs',:id,
                    CASE WHEN :changed THEN clock_timestamp() ELSE NULL END)
        """), {"listing": listing_url, "payload": json.dumps(notice), "id": tid, "changed": legal_change})
        if legal_change:
            conn.execute(text("""
                INSERT INTO verification_listing_changes(tender_id,changed_at)
                SELECT tender_id,legal_change_at FROM source_observations WHERE tender_id=:id
            """), {"id": tid})
        return tid


def _pending_holds():
    with database_engine().connect() as conn:
        return set(conn.exec_driver_sql("SELECT kind,url FROM pending_tender_legal_review").all())


def _hll_notice(**overrides):
    return {
        "key": "hll-known",
        "reference": HLL_HP_REFERENCE,
        "url": HLL_HP_ISSUER_MIRROR,
        "listed_end_date": "2099-12-09",
        "linked_notices": [],
        "unreviewed_related_count": 0,
        **overrides,
    }


def _mock_hll_result(monkeypatch, notices, digest):
    def advance(url, reference, continuation):
        assert (url, reference, continuation) == (HLL_LISTING, HLL_HP_REFERENCE, None)
        return sources.HLLListingProgress(result=(notices, digest))

    monkeypatch.setattr(worker, "advance_hll_listing", advance)


def _mock_gem_status(monkeypatch):
    def fetch(kind, url, reference):
        assert (kind, url, reference) == ("gem_status", worker.gem.LISTING, HLL_HP_REFERENCE)
        return [{
            "reference": HLL_HP_REFERENCE,
            "url": HLL_HP_ORIGINAL_URL,
            "source_end_timestamp": "2099-12-09T17:00:00Z",
            "gem_amendment": {
                "state": "none",
                "url": "https://bidplus.gem.gov.in/public-bid-other-details/10213965",
                "digest": "e" * 64,
            },
        }], "2" * 64

    monkeypatch.setattr(worker, "fetch_listing", fetch)


def _refused_scan_detail(monkeypatch):
    detail_url = HLL_HOST + "/tender/view/reference/" + "c" * 32 + "hYMain01"
    notice = _hll_notice(url=detail_url, notice_url=detail_url, kind="tender", categories=[],
                         potential_medical=True, listing_title="Supply of ICU Equipment to Himachal Pradesh",
                         institution_reference=HLL_HP_REFERENCE)
    requests = []

    def register(self, page):
        assert page == HLL_PAGES[0]
        requests.append(page.url)
        return FetchedPage([notice], 100, "1" * 64, page, followups=(HLL_PAGES[1],))

    def detail(url, **_):
        assert url == detail_url
        requests.append(url)
        raise FetchError("ACCESS_DENIED", "Fixture publisher refused the detail.", http_status=403)

    monkeypatch.setattr(HLLAdapter, "fetch_register_page", register)
    monkeypatch.setattr(hll, "check_robots", lambda url, robots: requests.append(robots))
    monkeypatch.setattr(hll, "public_get", detail)
    return notice, requests


@pytest.mark.parametrize("already_held", [True, False], ids=["held", "fresh-refusal"])
def test_hll_scanner_guards_inline_details_before_network(monkeypatch, already_held):
    notice, requests = _refused_scan_detail(monkeypatch)
    detail_url = notice["notice_url"]
    claim = scans_worker.Claim(uuid4(), "hll", HLL_PAGES[0].key, 1, HLL_LISTING,
                               "www.lifecarehll.com", uuid4(), 1)
    retry_at = datetime.now(timezone.utc) + timedelta(minutes=30)
    guards = []
    failures = []

    def authorize(claimed, url):
        guards.append((claimed, url))
        return ("ACCESS_DENIED", retry_at) if already_held else None

    monkeypatch.setattr(scans_worker, "authorize_hll_detail", authorize)
    monkeypatch.setattr(scans_worker, "fail_page", lambda *args, **kwargs: failures.append((args, kwargs)))
    scans_worker.process_claim(claim, HLLAdapter())
    assert guards == [(claim, detail_url)]
    assert requests == ([HLL_LISTING] if already_held else [HLL_LISTING, HLL_HOST + "/robots.txt", detail_url])
    [(args, kwargs)] = failures
    assert args[:2] == (claim, "DETAIL_ACCESS_HELD" if already_held else "ACCESS_DENIED")
    assert kwargs["detail_url"] == detail_url
    assert kwargs["detail_retry_at"] == (retry_at if already_held else None)
    assert kwargs["http"] == (None if already_held else 403)


@pytest.mark.parametrize("already_held", [True, False], ids=["held", "fresh-refusal"])
def test_hll_scanner_and_verifier_share_exact_inline_detail_hold(test_schema, monkeypatch, tmp_path, already_held):
    migrate()
    monkeypatch.setenv("CRITICALCARE_RUNTIME_DIR", str(tmp_path))
    tid = _seed_hll_tender(legal_change=False)
    notice, requests = _refused_scan_detail(monkeypatch)
    detail_url = notice["notice_url"]
    with scan_transaction() as conn:
        run = start_scan(conn, "deep", page_plan={"hll": list(HLL_PAGES[:2])})
        if already_held:
            original_hold = conn.execute("""
                INSERT INTO portal_listing_holds(host,source_key,page_key,url,method,block_code,cooldown_until)
                VALUES ('www.lifecarehll.com','hll',%s,%s,'GET','ACCESS_DENIED',clock_timestamp()+interval '10 minutes')
                RETURNING last_seen_at,cooldown_until
            """, (LEGACY_HLL_HOLD_PAGE_KEY, detail_url)).fetchone()

    assert scans_worker.process_one(uuid4())
    assert requests == ([HLL_LISTING] if already_held else [HLL_LISTING, HLL_HOST + "/robots.txt", detail_url])
    with scan_transaction() as conn:
        hold, = conn.execute("""
            SELECT source_key,page_key,url,method,block_code,last_seen_at,cooldown_until FROM portal_listing_holds
        """).fetchall()
        assert hold[:5] == ("hll", LEGACY_HLL_HOLD_PAGE_KEY, detail_url, "GET", "ACCESS_DENIED")
        if already_held:
            assert hold[5:] == original_hold
        block, next_allowed = conn.execute("""
            SELECT block_code,next_allowed FROM scan_hosts WHERE host='www.lifecarehll.com'
        """).fetchone()
        assert block is None and next_allowed < hold[6]
        first, second = conn.execute("""
            SELECT status,error_code,detail,retry_at,retryable FROM scan_pages WHERE scan_id=%s ORDER BY page_number
        """, (run,)).fetchall()
        assert first[:2] == ("failed", "DETAIL_ACCESS_HELD" if already_held else "ACCESS_DENIED")
        assert detail_url in first[2] and first[3:] == (hold[6], True)
        assert second[:2] == ("pending", None)

    checkpoint = {
        "version": 1, "url": HLL_LISTING, "reference": HLL_HP_REFERENCE,
        "started_at": datetime.now(timezone.utc).isoformat(), "page": None,
        "detail": 0, "fingerprints": ["1" * 64], "matches": [notice],
    }
    with database_engine().begin() as conn:
        job = conn.scalar(text("""
            INSERT INTO verification_jobs(tender_id,action,initialized) VALUES (:id,'verify',true) RETURNING id
        """), {"id": tid})
        conn.execute(text("""
            INSERT INTO verification_steps(job_id,kind,url,continuation) VALUES (:job,'hll_listing',:url,CAST(:state AS jsonb))
        """), {"job": job, "url": HLL_LISTING, "state": json.dumps(checkpoint)})
    assert worker.claim() == {}
    with database_engine().connect() as conn:
        assert conn.exec_driver_sql("SELECT code,measured_attempts FROM verification_steps").one() == ("ACCESS_DENIED", 0)


@pytest.mark.parametrize("resumed", [False, True], ids=["batch", "resumed"])
def test_hll_listing_fetch_scans_register_normalizes_date_and_merges_supplemental(monkeypatch, resumed):
    assert INSTITUTION_LISTINGS["hll_listing"] == "hll"
    assert HLL_LISTING == "https://www.lifecarehll.com/tender"
    assert HLL_LISTING in HLL_LISTINGS
    assert AUTOMATIC_SOURCES.count("hll") == 1

    supp_detail = HLL_HOST + "/tender/view/reference/" + "c" * 32 + "hYSupp01"
    supp_pdf = HLL_HOST + "/file/download/reference/" + "d" * 32 + "hYAmend1"
    supp_title = "Amendment for Supply of ICU Equipment to Himachal Pradesh"
    inst_ref = f"HLL/PSD/2026-27/TENDER/97 & {HLL_HP_REFERENCE} Dt.25.11.2026"

    pages_seen = []

    def fake_fetch(self, page):
        pages_seen.append(page.key)
        if page == HLL_PAGES[1]:
            return FetchedPage([{
                "key": "supp-key", "kind": "supplemental", "reference": HLL_HP_REFERENCE,
                "institution_reference": inst_ref, "listing_title": supp_title,
                "notice_url": supp_detail, "url": supp_detail, "categories": [],
            }], 100, "p2" * 32, page)
        if page == HLL_PAGES[0]:
            return FetchedPage([{
                "key": "primary-key", "kind": "tender", "reference": HLL_HP_REFERENCE,
                "institution_reference": inst_ref,
                "listing_title": "Supply of ICU Equipment to Himachal Pradesh",
                "notice_url": HLL_HOST + "/tender/view/reference/" + "a" * 32 + "hYMain01",
                "url": HLL_HP_ISSUER_MIRROR, "listing_notice_id": "12601",
                "listed_end_date_text": "09-12-2099 05:00 PM",
                "linked_notices": [], "unreviewed_related_count": 0, "categories": [],
            }], 100, "p1" * 32, page, followups=(HLL_PAGES[1],))
        pytest.fail(f"Unexpected page fetch after match: {page.key}")

    robots_checked = []
    monkeypatch.setattr(HLLAdapter, "fetch_register_page", fake_fetch)
    monkeypatch.setattr(sources, "check_robots", lambda target, robots: robots_checked.append((target, robots)))
    def fetch_detail(url, **_):
        assert url == supp_detail
        return _hll_detail_html(
            supp_title, inst_ref, (("Amendment", "12 Kb", f'<a href="{supp_pdf}">Download</a>'),), tender_id="12699"
        ).encode()

    monkeypatch.setattr(sources, "public_get", fetch_detail)

    if resumed:
        continuation = None
        for expected_calls, next_url in (
            ((["tenders-1"], []), HLL_PAGES[1].url),
            ((["tenders-1", "tenders-2"], []), HLL_HOST + "/tender/view/reference/" + "a" * 32 + "hYMain01"),
            ((["tenders-1", "tenders-2"], []), supp_detail),
        ):
            progress = sources.advance_hll_listing(HLL_LISTING, HLL_HP_REFERENCE, continuation)
            assert progress.result is None
            assert (pages_seen, robots_checked) == expected_calls
            continuation = json.loads(json.dumps(progress.continuation))
            assert sources.hll_lookup_unit(HLL_LISTING, HLL_HP_REFERENCE, continuation)[1] == next_url
        completed = sources.advance_hll_listing(HLL_LISTING, HLL_HP_REFERENCE, continuation)
        assert completed.continuation is None
        notices, digest = completed.result
    else:
        notices, digest = fetch_listing("hll_listing", HLL_LISTING, HLL_HP_REFERENCE)
    assert pages_seen == ["tenders-1", "tenders-2"]
    assert robots_checked == [(supp_detail, HLL_HOST + "/robots.txt")]
    assert len(digest) == 64
    assert len(notices) == 1
    matched = notices[0]
    assert matched["reference"] == HLL_HP_REFERENCE
    assert matched["url"] == HLL_HP_ISSUER_MIRROR
    assert matched["listed_end_date"] == "2099-12-09"
    assert matched["linked_notices"] == [{"label": "Amendment", "url": supp_pdf}]
    assert matched["unreviewed_related_count"] == 0

    with pytest.raises(FetchError) as bad_url:
        fetch_listing("hll_listing", "https://www.lifecarehll.com/other", HLL_HP_REFERENCE)
    assert bad_url.value.error_code == "UNSUPPORTED_ROUTE"


def test_hll_listing_clears_listing_change_only_after_matching_post_change_check(test_schema, monkeypatch, tmp_path):
    migrate()
    monkeypatch.setenv("CRITICALCARE_RUNTIME_DIR", str(tmp_path))
    tid = _seed_hll_tender()
    assert _pending_holds() == {("listing_change", HLL_LISTING)}
    with database_engine().connect() as conn:
        assert conn.exec_driver_sql("SELECT count(*) FROM active_tenders").scalar_one() == 0

    original_pdf = pdf([
        "Bid Number: " + HLL_HP_REFERENCE,
        "Item Category: Syringe Pump",
        "Consignee Address: KNH Shimla, Himachal Pradesh",
        "Closing Date: 09-12-2099 17:00:00",
    ])
    monkeypatch.setattr(worker, "retrieve_document", lambda _url: (original_pdf, "pdf"))
    _mock_gem_status(monkeypatch)

    # 1. An unmatched HLL listing check cannot clear the HLL listing_change hold even when GeM confirms open.
    _mock_hll_result(monkeypatch, [], "1" * 64)
    worker.enqueue(worker.VerificationRequest(tender_id=tid, action="verify"))
    run_to_finish(tid)
    with database_engine().connect() as conn:
        assert conn.exec_driver_sql("SELECT procurement_status,review_state FROM tenders").one() == ("open", "confirmed")
        assert conn.exec_driver_sql(
            "SELECT state,code FROM verification_steps WHERE kind='hll_listing' ORDER BY id DESC LIMIT 1"
        ).one() == ("partial", "LISTING_UNCONFIRMED")
        assert conn.exec_driver_sql("SELECT count(*) FROM active_tenders").scalar_one() == 0
    assert _pending_holds() == {("listing_change", HLL_LISTING)}

    # 2. A post-change matching HLL listing check with zero unreviewed amendments clears the hold.
    with database_engine().begin() as conn:
        conn.exec_driver_sql("TRUNCATE verification_source_cache")

    _mock_hll_result(monkeypatch, [_hll_notice()], "3" * 64)
    worker.enqueue(worker.VerificationRequest(tender_id=tid, action="verify"))
    run_to_finish(tid)
    with database_engine().connect() as conn:
        assert conn.exec_driver_sql(
            "SELECT state,code FROM verification_steps WHERE kind='hll_listing' ORDER BY id DESC LIMIT 1"
        ).one() == ("complete", None)
        assert conn.exec_driver_sql(
            "SELECT value,source_url FROM verification_evidence WHERE field='corrigenda_listing' ORDER BY id DESC LIMIT 1"
        ).one() == ("0 linked notices", HLL_LISTING)
        assert conn.exec_driver_sql("SELECT count(*) FROM active_tenders").scalar_one() == 1
    assert _pending_holds() == set()

    # 3. If the job's document evidence predates the HLL listing change, the hold stays active.
    with database_engine().begin() as conn:
        conn.exec_driver_sql("""
            UPDATE verification_steps SET evidence_checked_at=now()-interval '2 days'
            WHERE kind='document'
        """)
    assert _pending_holds() == {("listing_change", HLL_LISTING)}
    with database_engine().connect() as conn:
        assert conn.exec_driver_sql("SELECT count(*) FROM active_tenders").scalar_one() == 0


def test_hll_unreviewed_amendment_keeps_tender_held_out_of_active_tenders(test_schema, monkeypatch, tmp_path):
    migrate()
    monkeypatch.setenv("CRITICALCARE_RUNTIME_DIR", str(tmp_path))
    tid = _seed_hll_tender()
    amendment_url = HLL_HOST + "/file/download/reference/" + "f" * 32 + "hYAmend2"
    original_pdf = pdf([
        "Bid Number: " + HLL_HP_REFERENCE,
        "Item Category: Syringe Pump",
        "Consignee Address: KNH Shimla, Himachal Pradesh",
        "Closing Date: 09-12-2099 17:00:00",
    ])
    amendment_pdf = pdf([
        "Bid Number: " + HLL_HP_REFERENCE,
        "Corrigendum Date: 20-11-2026",
        "Revised technical compliance terms attached.",
    ])

    monkeypatch.setattr(
        worker, "retrieve_document",
        lambda url: (amendment_pdf if url == amendment_url else original_pdf, "pdf"),
    )

    _mock_gem_status(monkeypatch)
    _mock_hll_result(monkeypatch, [_hll_notice(linked_notices=[{"label": "Amendment", "url": amendment_url}])], "5" * 64)
    worker.enqueue(worker.VerificationRequest(tender_id=tid, action="verify"))
    run_to_finish(tid)
    with database_engine().connect() as conn:
        assert conn.exec_driver_sql(
            "SELECT url,state,code FROM verification_steps WHERE kind='related' ORDER BY id DESC LIMIT 1"
        ).one() == (amendment_url, "partial", "AMENDMENT_REVIEW")
        assert conn.exec_driver_sql("SELECT procurement_status FROM tenders").scalar_one() == "unknown"
        assert conn.exec_driver_sql("SELECT count(*) FROM active_tenders").scalar_one() == 0
    assert _pending_holds() == {("amendment", amendment_url), ("listing_change", HLL_LISTING)}


def test_hll_unreviewed_external_link_keeps_tender_held_out_of_active_tenders(test_schema, monkeypatch, tmp_path):
    migrate()
    monkeypatch.setenv("CRITICALCARE_RUNTIME_DIR", str(tmp_path))
    tid = _seed_hll_tender()
    original_pdf = pdf([
        "Bid Number: " + HLL_HP_REFERENCE,
        "Item Category: Syringe Pump",
        "Consignee Address: KNH Shimla, Himachal Pradesh",
        "Closing Date: 09-12-2099 17:00:00",
    ])
    monkeypatch.setattr(worker, "retrieve_document", lambda _url: (original_pdf, "pdf"))

    _mock_gem_status(monkeypatch)
    _mock_hll_result(monkeypatch, [_hll_notice(unreviewed_related_count=1)], "8" * 64)
    worker.enqueue(worker.VerificationRequest(tender_id=tid, action="verify"))
    run_to_finish(tid)
    with database_engine().connect() as conn:
        assert conn.exec_driver_sql(
            "SELECT url,state,code FROM verification_steps WHERE kind='related' ORDER BY id DESC LIMIT 1"
        ).one() == (HLL_LISTING, "blocked", "UNSUPPORTED_ROUTE")
        assert conn.exec_driver_sql("SELECT count(*) FROM active_tenders").scalar_one() == 0
    assert _pending_holds() == {("amendment", HLL_LISTING), ("listing_change", HLL_LISTING)}


def test_hll_listing_resumes_the_same_step_after_expired_lease_and_timeout(test_schema, monkeypatch, tmp_path):
    migrate()
    monkeypatch.setenv("CRITICALCARE_RUNTIME_DIR", str(tmp_path))
    tid = _seed_hll_tender()
    title = "Supply of ICU Equipment to Himachal Pradesh"
    detail_url = HLL_HOST + "/tender/view/reference/" + "a" * 32 + "hYMain01"
    notice = _hll_notice(url=detail_url, notice_url=detail_url, kind="tender", listing_title=title,
                         institution_reference=HLL_HP_REFERENCE)
    requests = []
    time_out = False

    def fetch_register(self, page):
        requests.append(page.url)
        if page == HLL_PAGES[0]:
            return FetchedPage([notice], 100, "1" * 64, page, followups=(HLL_PAGES[1],))
        assert page == HLL_PAGES[1]
        if time_out:
            raise FetchError("TIMEOUT", "Fixture register request timed out.")
        return FetchedPage([], 100, "2" * 64, page)

    def fetch_detail(url, **_):
        assert url == detail_url
        requests.append(url)
        return _hll_detail_html(
            title, HLL_HP_REFERENCE, (("Tender details", "12 Kb", f'<a href="{HLL_HP_ISSUER_MIRROR}">Download</a>'),)
        ).encode()

    monkeypatch.setattr(HLLAdapter, "fetch_register_page", fetch_register)
    monkeypatch.setattr(sources, "check_robots", lambda *_: None)
    monkeypatch.setattr(sources, "public_get", fetch_detail)

    def claim_hll(url):
        with database_engine().begin() as conn:
            conn.execute(text("UPDATE scan_hosts SET next_allowed=NULL WHERE host=:host"), {"host": "www.lifecarehll.com"})
            conn.execute(text("UPDATE verification_jobs SET not_before=clock_timestamp() WHERE tender_id=:id"), {"id": tid})
        task = worker.claim()
        assert task["tender"]["id"] == tid and task["step"]["kind"] == "hll_listing"
        assert task["resource"]["url"] == url
        return task

    def saved_step():
        with database_engine().connect() as conn:
            return conn.exec_driver_sql("""
                SELECT s.id,s.state,s.continuation,s.evidence_checked_at,j.state AS job_state,j.lease_token,j.error_code
                FROM verification_steps s JOIN verification_jobs j ON j.id=s.job_id WHERE s.kind='hll_listing'
            """).mappings().one()

    assert worker.enqueue(worker.VerificationRequest(tender_id=tid, action="recheck_corrigenda"))["queued"] == 1
    first = claim_hll(HLL_LISTING)
    assert worker.process_verification_task(first)
    page_two = saved_step()
    assert page_two["continuation"]["page"] == 2
    assert (page_two["id"], page_two["state"], page_two["job_state"], page_two["lease_token"],
            page_two["evidence_checked_at"]) == (first["step"]["id"], "queued", "queued", None, None)
    assert _pending_holds() == {("listing_change", HLL_LISTING)}

    stale = claim_hll(HLL_PAGES[1].url)
    with database_engine().begin() as conn:
        for table in ("scan_hosts", "verification_jobs"):
            conn.execute(text(f"UPDATE {table} SET lease_until=clock_timestamp() WHERE lease_token=:token"),
                         {"token": stale["token"]})
    replacement = claim_hll(HLL_PAGES[1].url)
    assert replacement["token"] != stale["token"]
    assert worker.process_verification_task(stale)
    after_stale = saved_step()
    assert after_stale["lease_token"] == replacement["token"]
    assert after_stale["continuation"] == page_two["continuation"]

    time_out = True
    assert worker.process_verification_task(replacement)
    after_timeout = saved_step()
    assert after_timeout["continuation"] == page_two["continuation"]
    assert (after_timeout["job_state"], after_timeout["error_code"]) == ("queued", "TIMEOUT")
    time_out = False

    retry = claim_hll(HLL_PAGES[1].url)
    assert retry["step"]["continuation"] == page_two["continuation"]
    assert worker.process_verification_task(retry)
    before_detail = saved_step()
    assert before_detail["continuation"]["page"] is None
    assert before_detail["evidence_checked_at"] is None
    with database_engine().connect() as conn:
        assert conn.exec_driver_sql("SELECT count(*) FROM verification_evidence").scalar_one() == 0
        assert conn.exec_driver_sql("SELECT count(*) FROM verification_source_cache").scalar_one() == 0

    detail = claim_hll(detail_url)
    assert worker.process_verification_task(detail)
    final = saved_step()
    snapshot_started = datetime.fromisoformat(page_two["continuation"]["started_at"])
    assert (final["id"], final["state"], final["continuation"], final["evidence_checked_at"]) == (
        first["step"]["id"], "complete", None, snapshot_started,
    )
    with database_engine().connect() as conn:
        assert conn.exec_driver_sql("""
            SELECT value,observed_at FROM verification_evidence WHERE field='corrigenda_listing'
        """).one() == ("0 linked notices", snapshot_started)
        assert conn.exec_driver_sql("SELECT checked_at FROM verification_source_cache").scalar_one() == snapshot_started
    assert requests == [HLL_LISTING, HLL_PAGES[1].url, HLL_PAGES[1].url, HLL_PAGES[1].url, detail_url]


def test_migration_0037_preserves_prior_legal_holds_and_round_trips(test_schema):
    cfg = Config("alembic.ini")
    migrate()
    tid = _seed_hll_tender()
    with database_engine().begin() as conn:
        job = conn.execute(
            text("INSERT INTO verification_jobs(tender_id,action) VALUES(:id,'verify') RETURNING id,tender_id"),
            {"id": tid},
        ).mappings().one()
        conn.execute(text("""
            INSERT INTO verification_steps(job_id,kind,url,state,digest,evidence_checked_at)
            VALUES (:job,'document',:doc,'complete','doc-hash',clock_timestamp()),
                   (:job,'hll_listing',:list,'complete','list-hash',clock_timestamp())
        """), {"job": job["id"], "doc": HLL_HP_ISSUER_MIRROR, "list": HLL_LISTING})
        worker.evidence(conn, job, "corrigenda_listing", "0 linked notices", "Institution tender row",
                        "The matching public row lists 0 related notice(s).", HLL_LISTING, "a" * 64)
    assert _pending_holds() == set()

    # Verify 0021 MATERIAL_AMENDMENT_REVIEW and 0023 manual-document holds remain intact in 0037.
    manual_digest = "b" * 64
    with database_engine().begin() as conn:
        conn.execute(text("""
            INSERT INTO verification_steps(job_id,kind,url,state,code,digest,evidence_checked_at)
            VALUES (:job,'document',:doc,'partial','MATERIAL_AMENDMENT_REVIEW',:digest,clock_timestamp())
        """), {"job": job["id"], "doc": HLL_HP_ORIGINAL_URL, "digest": "c" * 64})
        conn.execute(text("""
            INSERT INTO document_files(digest,kind,bytes,findings) VALUES (:digest,'pdf',12,'{}')
        """), {"digest": manual_digest})
        manual_doc = conn.scalar(text("""
            INSERT INTO tender_documents(tender_id,digest,filename,source_url,provenance,manual_amendment_at)
            VALUES (:id,:digest,'amend.pdf',NULL,'manual_upload',clock_timestamp())
            RETURNING id
        """), {"id": tid, "digest": manual_digest})
    assert _pending_holds() == {
        ("amendment", HLL_HP_ORIGINAL_URL),
        ("amendment", f"manual-document:{manual_doc}"),
        ("listing_change", HLL_LISTING),
    }

    # Remove the material/manual holds and verify downgrade -> upgrade round-trip cleanly toggles hll_listing clearance.
    with database_engine().begin() as conn:
        conn.execute(text("DELETE FROM verification_steps WHERE code='MATERIAL_AMENDMENT_REVIEW'"))
        conn.execute(text("UPDATE tender_documents SET manual_amendment_at=NULL WHERE id=:doc"), {"doc": manual_doc})
    assert _pending_holds() == set()
    command.downgrade(cfg, "0036_gem_cancellation")
    assert _pending_holds() == {("listing_change", HLL_LISTING)}
    command.upgrade(cfg, "head")
    assert _pending_holds() == set()
