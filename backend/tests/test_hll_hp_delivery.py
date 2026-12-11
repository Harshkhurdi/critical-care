from collections import Counter
import json

from alembic import command
from alembic.config import Config
import pytest
from sqlalchemy import text

from critical_app import auto_verify as worker
from critical_app import auto_verify_sources as sources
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
from tests.test_auto_verify import pdf, run_to_finish
from tests.test_foundation import migrate, test_schema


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


def test_hll_listing_fetch_scans_register_normalizes_date_and_merges_supplemental(monkeypatch):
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
        if page == HLL_PAGES[0]:
            return FetchedPage([{
                "key": "supp-key", "kind": "supplemental", "reference": HLL_HP_REFERENCE,
                "institution_reference": inst_ref, "listing_title": supp_title,
                "notice_url": supp_detail, "url": supp_detail, "categories": [],
            }], 100, "p1" * 32, page)
        if page == HLL_PAGES[1]:
            return FetchedPage([{
                "key": "primary-key", "kind": "tender", "reference": HLL_HP_REFERENCE,
                "institution_reference": inst_ref,
                "listing_title": "Supply of ICU Equipment to Himachal Pradesh",
                "notice_url": HLL_HOST + "/tender/view/reference/" + "a" * 32 + "hYMain01",
                "url": HLL_HP_ISSUER_MIRROR, "listing_notice_id": "12601",
                "listed_end_date_text": "09-12-2099 05:00 PM",
                "linked_notices": [], "unreviewed_related_count": 0, "categories": [],
            }], 100, "p2" * 32, page)
        pytest.fail(f"Unexpected page fetch after match: {page.key}")

    robots_checked = []
    monkeypatch.setattr(HLLAdapter, "fetch", fake_fetch)
    monkeypatch.setattr(sources, "check_robots", lambda target, robots: robots_checked.append((target, robots)))
    monkeypatch.setattr(
        sources, "public_get",
        lambda url, **_: _hll_detail_html(
            supp_title, inst_ref, (("Amendment", "12 Kb", f'<a href="{supp_pdf}">Download</a>'),), tender_id="12699"
        ).encode(),
    )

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

    gem_notice = [{
        "reference": HLL_HP_REFERENCE,
        "url": HLL_HP_ORIGINAL_URL,
        "source_end_timestamp": "2099-12-09T17:00:00Z",
        "gem_amendment": {
            "state": "none",
            "url": "https://bidplus.gem.gov.in/public-bid-other-details/10213965",
            "digest": "e" * 64,
        },
    }]

    # 1. An unmatched HLL listing check cannot clear the HLL listing_change hold even when GeM confirms open.
    def unmatched_hll(kind, url, ref):
        if kind == "hll_listing":
            assert url == HLL_LISTING and ref == HLL_HP_REFERENCE
            return [], "1" * 64
        if kind == "gem_status":
            return gem_notice, "2" * 64
        pytest.fail(f"Unexpected listing kind: {kind}")

    monkeypatch.setattr(worker, "fetch_listing", unmatched_hll)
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

    def matched_hll(kind, url, ref):
        if kind == "hll_listing":
            assert url == HLL_LISTING and ref == HLL_HP_REFERENCE
            return [{
                "key": "hll-known",
                "reference": HLL_HP_REFERENCE,
                "url": HLL_HP_ISSUER_MIRROR,
                "listed_end_date": "2099-12-09",
                "linked_notices": [],
                "unreviewed_related_count": 0,
            }], "3" * 64
        if kind == "gem_status":
            return gem_notice, "4" * 64
        pytest.fail(f"Unexpected listing kind: {kind}")

    monkeypatch.setattr(worker, "fetch_listing", matched_hll)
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

    def hll_with_amendment(kind, url, ref):
        if kind == "hll_listing":
            return [{
                "key": "hll-known",
                "reference": HLL_HP_REFERENCE,
                "url": HLL_HP_ISSUER_MIRROR,
                "listed_end_date": "2099-12-09",
                "linked_notices": [{"label": "Amendment", "url": amendment_url}],
                "unreviewed_related_count": 0,
            }], "5" * 64
        if kind == "gem_status":
            return [{
                "reference": HLL_HP_REFERENCE,
                "url": HLL_HP_ORIGINAL_URL,
                "source_end_timestamp": "2099-12-09T17:00:00Z",
                "gem_amendment": {
                    "state": "none",
                    "url": "https://bidplus.gem.gov.in/public-bid-other-details/10213965",
                    "digest": "6" * 64,
                },
            }], "7" * 64
        pytest.fail(f"Unexpected listing kind: {kind}")

    monkeypatch.setattr(worker, "fetch_listing", hll_with_amendment)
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

    def hll_with_unreviewed_link(kind, url, ref):
        if kind == "hll_listing":
            return [{
                "key": "hll-known",
                "reference": HLL_HP_REFERENCE,
                "url": HLL_HP_ISSUER_MIRROR,
                "listed_end_date": "2099-12-09",
                "linked_notices": [],
                "unreviewed_related_count": 1,
            }], "8" * 64
        if kind == "gem_status":
            return [{
                "reference": HLL_HP_REFERENCE,
                "url": HLL_HP_ORIGINAL_URL,
                "source_end_timestamp": "2099-12-09T17:00:00Z",
                "gem_amendment": {
                    "state": "none",
                    "url": "https://bidplus.gem.gov.in/public-bid-other-details/10213965",
                    "digest": "9" * 64,
                },
            }], "0" * 64
        pytest.fail(f"Unexpected listing kind: {kind}")

    monkeypatch.setattr(worker, "fetch_listing", hll_with_unreviewed_link)
    worker.enqueue(worker.VerificationRequest(tender_id=tid, action="verify"))
    run_to_finish(tid)
    with database_engine().connect() as conn:
        assert conn.exec_driver_sql(
            "SELECT url,state,code FROM verification_steps WHERE kind='related' ORDER BY id DESC LIMIT 1"
        ).one() == (HLL_LISTING, "blocked", "UNSUPPORTED_ROUTE")
        assert conn.exec_driver_sql("SELECT count(*) FROM active_tenders").scalar_one() == 0
    assert _pending_holds() == {("amendment", HLL_LISTING), ("listing_change", HLL_LISTING)}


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
