from uuid import uuid4

import pytest

from critical_app import auto_verify, auto_verify_sources, scans, scans_worker
from critical_app.adapters import ADAPTERS
from critical_app.adapters.aiims_jammu import ADAPTER as ARCHIVED_ADAPTER
from critical_app.adapters.aiims_jammu import GEM_MIRROR, ORIGIN, PAGES, SOURCE, document_route as archive_route, identity_page, parse_listing
from critical_app.adapters.types import FetchedPage
from critical_app.auto_verify_sources import document_route
from critical_app.database import database_engine
from tests.test_foundation import migrate, test_schema  # noqa: F401


VENTILATOR = f"{ORIGIN}/wp-content/uploads/2026/11/GeM-Bidding-10167158-3.pdf"
AMBULANCE = f"{ORIGIN}/wp-content/uploads/2024/09/GeM-Bidding-6905758-1.pdf"
CORRIGENDUM = f"{ORIGIN}/wp-content/uploads/2024/09/Extension-1.pdf"
REF = "GEM/2024/B/5400351"


@pytest.fixture
def isolated_archived_adapter(monkeypatch):
    """Keep the historical ingestion cases as offline component regressions."""
    def unexpected_fetch(page):
        pytest.fail(f"An archived adapter test attempted a real request for {page.key}")

    monkeypatch.setattr(ARCHIVED_ADAPTER, "fetch", unexpected_fetch)
    monkeypatch.setitem(ADAPTERS, SOURCE, ARCHIVED_ADAPTER)
    monkeypatch.setattr(scans_worker, "DIRECT_JAMMU_AUTOMATION_ENABLED", True)
    monkeypatch.setattr(auto_verify, "DIRECT_JAMMU_AUTOMATION_ENABLED", True)
    monkeypatch.setattr(auto_verify_sources, "DIRECT_JAMMU_AUTOMATION_ENABLED", True)
    enabled = sorted(set(auto_verify.enabled_sources()) | {SOURCE})
    monkeypatch.setattr(auto_verify, "enabled_sources", lambda: enabled)
    monkeypatch.setattr(scans_worker, "enabled_sources", lambda: enabled)
    monkeypatch.setattr(scans_worker, "AUTOMATIC_SOURCES", (*scans_worker.AUTOMATIC_SOURCES, SOURCE))
    monkeypatch.setattr(scans_worker, "JAMMU_RECORD_ENABLED", """(t.source_key<>'aiims-jammu' OR EXISTS (
        SELECT FROM source_observations o WHERE o.source_key='aiims-jammu' AND o.tender_id=t.id
          AND o.payload ? 'listing_title'
    ))""")


def tender_html(url=AMBULANCE, title=f"Equipments For Ambulance ({REF}) transport ventilator", extra=""):
    return f"""
    <table id="tablepress-2"><tr><th>Upload Date</th><th>Title of Tender</th><th>Download</th></tr>
    <tr><td>14.09.2024</td><td>{title}{extra}</td><td><a href="{url}">PDF</a></td></tr>
    <tr><td>Previous Tenders</td><td><a href="{ORIGIN}/open-tenders/">Link</a></td><td></td></tr>
    </table>
    """


def test_jammu_preserves_row_roles_and_limits_attachment_routes():
    page = PAGES[0]
    html = tender_html(extra=f'<br><a href="{CORRIGENDUM}">Corrigendum 1</a>')
    notice, = parse_listing(html, page)
    assert notice["reference"] == REF
    assert notice["categories"] == ["VENTILATORS"]
    assert notice["linked_notices"] == [{"url": CORRIGENDUM, "label": "Corrigendum 1"}]
    assert notice["date"].startswith("2024-09-14")
    pac, = parse_listing(tender_html(title="Call for objection for a ventilator on proprietary basis"), page)
    assert pac["kind"] == "non_competitive" and not pac["categories"]
    assert archive_route(VENTILATOR) == (VENTILATOR, "pdf")
    assert document_route(VENTILATOR) is None
    assert identity_page(VENTILATOR).url == VENTILATOR
    assert GEM_MIRROR.search("Final-GeM-Bidding-10137208.pdf")
    for unsupported in (VENTILATOR + "?external=1", VENTILATOR.replace(".pdf", ".docx"),
                        VENTILATOR.replace("/2026/11/", "/2026/11/../"),
                        VENTILATOR.replace("www.aiimsjammu.edu.in", "www.aiimsjammu.edu.in.example.test")):
        assert document_route(unsupported) is None


def test_jammu_scan_reuses_exact_gem_owner_and_queues_verification(test_schema, monkeypatch, isolated_archived_adapter):
    migrate()
    adapter = ADAPTERS[SOURCE]
    page = PAGES[0]
    rows = parse_listing(tender_html(extra=f'<a href="{CORRIGENDUM}">Corrigendum 1</a>'), page)
    monkeypatch.setattr(adapter, "fetch", lambda spec: FetchedPage(rows, 1024, "listing", spec))
    with scans.transaction() as conn:
        conn.execute("""
            INSERT INTO sources(key,name,url,direct_opt_in)
            VALUES(%s,'AIIMS Jammu',%s,true),('gem','GeM','https://bidplus.gem.gov.in',false)
        """, (SOURCE, page.url))
        archived = conn.execute("""
            INSERT INTO tenders(identity_namespace,official_id,title,source_key,url)
            VALUES('aiims-jammu','GeM-Bidding-6905758-1.pdf','Historic capture','aiims-jammu',%s) RETURNING id
        """, (AMBULANCE,)).fetchone()[0]
        conn.execute("""
            INSERT INTO source_observations(source_key,listing_url,observation_key,payload,content_hash,tender_id)
            VALUES(%s,%s,%s,'{"title":"Historic capture"}','prior',%s)
        """, (SOURCE, page.url, AMBULANCE, archived))
        owner = conn.execute("""
            INSERT INTO tenders(identity_namespace,official_id,title,source_key,url)
            VALUES('gem:exact',%s,'Existing GeM original','gem','https://bidplus.gem.gov.in/showbidDocument/6905758')
            RETURNING id
        """, (REF,)).fetchone()[0]
        scan_id = scans.start_scan(conn, "quick", page_plan={SOURCE: [page]})
    assert scans_worker.process_one(uuid4())
    with scans.transaction() as conn:
        assert conn.execute("SELECT status FROM scans WHERE id=%s", (scan_id,)).fetchone() == ("completed",)
        assert conn.execute("SELECT count(*) FROM tenders").fetchone() == (2,)
        assert conn.execute("SELECT tender_id,payload->>'title' FROM source_observations WHERE content_hash='prior'").fetchone() == (archived, "Historic capture")
        assert conn.execute("SELECT tender_id FROM source_observations WHERE payload->>'reference'=%s", (REF,)).fetchone() == (owner,)
        assert conn.execute("SELECT tender_id,state FROM verification_jobs").fetchall() == [(owner, "queued")]
    with database_engine().begin() as conn:
        tender = auto_verify.lock_tender(conn, owner)
        job = conn.exec_driver_sql("SELECT * FROM verification_jobs").mappings().one()
        auto_verify.initialize(conn, job, tender)
        assert ("document", AMBULANCE) in conn.exec_driver_sql("SELECT kind,url FROM verification_steps").all()
        assert ("related", CORRIGENDUM) in conn.exec_driver_sql("SELECT kind,url FROM verification_steps").all()


def test_jammu_identity_checkpoint_keeps_unknown_mirror_out_of_canonical_register(test_schema, monkeypatch, isolated_archived_adapter):
    migrate()
    adapter = ADAPTERS[SOURCE]
    page = PAGES[0]
    check = identity_page(VENTILATOR)
    rows = parse_listing(tender_html(url=VENTILATOR, title="Tender for ICU ventilator for AIIMS Vijaypur"), page)
    ref = "GEM/2026/B/8257225"
    monkeypatch.setattr(adapter, "fetch", lambda spec: (
        FetchedPage(rows, 128, "listing", spec, followups=(check,)) if spec == page else
        FetchedPage([{"reference": ref, "url": VENTILATOR}], 256, "document", spec)
    ))
    with scans.transaction() as conn:
        conn.execute("INSERT INTO sources(key,name,url,direct_opt_in) VALUES(%s,'AIIMS Jammu',%s,true)", (SOURCE, page.url))
        scan_id = scans.start_scan(conn, "quick", page_plan={SOURCE: [page]})
    assert scans_worker.process_one(uuid4())
    with scans.transaction() as conn:
        assert conn.execute("SELECT count(*) FROM tenders").fetchone() == (0,)
        assert conn.execute("SELECT page_key FROM scan_pages WHERE status='pending'").fetchone() == (check.key,)
        conn.execute("UPDATE scan_hosts SET next_allowed=now()")
    assert scans_worker.process_one(uuid4())
    with scans.transaction() as conn:
        assert conn.execute("SELECT status FROM scans WHERE id=%s", (scan_id,)).fetchone() == ("completed",)
        assert conn.execute("SELECT official_id,source_key FROM tenders").fetchone() == (ref, SOURCE)
        assert conn.execute("SELECT state FROM verification_jobs").fetchone() == ("queued",)


def test_failed_jammu_original_keeps_sibling_checkpoints_available(test_schema, monkeypatch, isolated_archived_adapter):
    migrate()
    adapter = ADAPTERS[SOURCE]
    first = identity_page(VENTILATOR)
    second = identity_page(AMBULANCE)
    from critical_app.adapters import FetchError

    def timed_out(page):
        raise FetchError("TIMEOUT", "Original timed out.")

    monkeypatch.setattr(adapter, "fetch", timed_out)
    with scans.transaction() as conn:
        conn.execute("INSERT INTO sources(key,name,url,direct_opt_in) VALUES(%s,'AIIMS Jammu',%s,true)", (SOURCE, PAGES[0].url))
        scans.start_scan(conn, "deep", page_plan={SOURCE: [first, second]})
    assert scans_worker.process_one(uuid4())
    with scans.transaction() as conn:
        assert {status for status, in conn.execute("SELECT status FROM scan_pages")} == {"failed", "pending"}


def test_exact_nic_publication_reuses_one_uuid_in_both_discovery_orders(test_schema):
    migrate()
    jammu, cppp = ARCHIVED_ADAPTER, ADAPTERS["cppp"]
    jammu_page, cppp_page = PAGES[0], cppp.plan()[0]
    references = ("2024_AIMSJ_742408_2", "2024_AIMSJ_742408_3")
    with scans.transaction() as conn:
        for source, url in ((SOURCE, jammu_page.url), ("cppp", cppp_page.url)):
            conn.execute("INSERT INTO sources(key,name,url) VALUES(%s,%s,%s)", (source, source, url))
    for reference, order in zip(references, ((jammu, cppp), (cppp, jammu))):
        owners = []
        for adapter in order:
            page = jammu_page if adapter == jammu else cppp_page
            url = VENTILATOR.replace("10167158-3", reference)
            notice, = parse_listing(tender_html(url, f"Tender for ICU ventilator tender ID {reference}"), jammu_page)
            if adapter == cppp:
                notice["url"] = cppp_page.url
            with scans.transaction() as conn:
                result = adapter.persist(conn, FetchedPage([notice], 128, "listing", page))
                owners.extend(result.tender_ids)
        assert len(owners) == 2 and owners[0] == owners[1]
    with scans.transaction(snapshot=True) as conn:
        assert conn.execute("SELECT count(*) FROM tenders").fetchone() == (2,)
        assert conn.execute("SELECT count(*) FROM source_observations WHERE tender_id IS NOT NULL").fetchone() == (4,)


def test_jammu_standalone_corrective_notice_survives_reverse_publication_order(test_schema, isolated_archived_adapter):
    migrate()
    page = PAGES[0]
    adapter = ADAPTERS[SOURCE]
    amendment, = parse_listing(tender_html(CORRIGENDUM, f"Corrigendum for cancellation of tender {REF}"), page)
    original, = parse_listing(tender_html(), page)
    with scans.transaction() as conn:
        conn.execute("INSERT INTO sources(key,name,url) VALUES(%s,'AIIMS Jammu',%s)", (SOURCE, page.url))
        adapter.persist(conn, FetchedPage([amendment], 128, "amendment", page))
        saved = conn.execute("SELECT id,tender_id,content_hash FROM source_observations").fetchone()
        assert saved[1] is None
    with scans.transaction() as conn:
        result = adapter.persist(conn, FetchedPage([original], 128, "original", page))
        assert conn.execute("SELECT tender_id::text,content_hash FROM source_observations WHERE id=%s", (saved[0],)).fetchone() == (
            result.tender_ids[0], saved[2],
        )
        assert scans_worker.queue_listing_verification(conn, SOURCE, result.tender_ids) == 1
        assert conn.execute("SELECT EXISTS(SELECT 1 FROM pending_tender_legal_review)").fetchone() == (True,)
    with database_engine().begin() as conn:
        job = conn.exec_driver_sql("SELECT * FROM verification_jobs").mappings().one()
        tender = auto_verify.lock_tender(conn, job["tender_id"])
        auto_verify.initialize(conn, job, tender)
        steps = conn.exec_driver_sql("SELECT kind,url FROM verification_steps").all()
        assert ("related", CORRIGENDUM) in steps
        assert ("jammu_listing", page.url) in steps


def test_high_end_ctvs_monitor_is_a_document_review_lead():
    title = "Tender for the purchase of HIGH END MONITOR for Department of CTVS of AIIMS Jammu"
    row, = parse_listing(tender_html(title=title), PAGES[0])
    assert row["categories"] == []
    assert row["potential_medical"] is True


def test_jammu_identity_rejects_geM_reference_mentioned_only_as_history(monkeypatch):
    import pymupdf
    import pytest

    from critical_app.adapters import FetchError
    from critical_app.adapters import aiims_jammu as module

    def pdf_with_text(text):
        with pymupdf.open() as pdf:
            pdf.new_page().insert_text((40, 40), text)
            return pdf.tobytes()

    monkeypatch.setattr(module, "check_robots", lambda *args: None)
    body = pdf_with_text("Earlier contract GEM/2024/B/7154343 was cancelled.")
    monkeypatch.setattr(module, "public_get", lambda *args, **kwargs: body)
    with pytest.raises(FetchError) as exc:
        ARCHIVED_ADAPTER.fetch(identity_page(VENTILATOR))
    assert exc.value.error_code == "IDENTITY_UNCONFIRMED"

    body = pdf_with_text("Bid Number: GEM/2026/B/7229740")
    page = ARCHIVED_ADAPTER.fetch(identity_page(VENTILATOR))
    assert page.data == [{"url": VENTILATOR, "reference": "GEM/2026/B/7229740"}]


def test_geM_discovery_links_earlier_jammu_cancellation_and_keeps_legal_hold(test_schema):
    migrate()
    page = PAGES[0]
    jammu, gem = ARCHIVED_ADAPTER, ADAPTERS["gem"]
    published, = parse_listing(tender_html(CORRIGENDUM, f"Corrigendum cancelling tender {REF}"), page)
    gem_page = gem.plan()[0]
    with scans.transaction() as conn:
        for adapter, listing in ((jammu, page), (gem, gem_page)):
            conn.execute("INSERT INTO sources(key,name,url) VALUES(%s,%s,%s)", (adapter.source, adapter.source, listing.url))
        jammu.persist(conn, FetchedPage([published], 128, "cancellation", page))
    original = {"key": REF, "kind": "tender", "reference": REF, "categories": ["VENTILATORS"],
                "url": "https://bidplus.gem.gov.in/showbidDocument/6905758"}
    with scans.transaction() as conn:
        saved = gem.persist(conn, FetchedPage([original], 300, "gem-bid", gem_page))
        assert scans_worker.queue_listing_verification(conn, "gem", saved.tender_ids) == 1
        assert conn.execute("SELECT DISTINCT kind FROM pending_tender_legal_review").fetchall() == [("listing_change",)]
    with database_engine().begin() as conn:
        job = conn.exec_driver_sql("SELECT * FROM verification_jobs").mappings().one()
        tender = auto_verify.lock_tender(conn, job["tender_id"])
        auto_verify.initialize(conn, job, tender)
        steps = conn.exec_driver_sql("SELECT kind,url FROM verification_steps").all()
        assert not any(url.startswith(ORIGIN) for _, url in steps)
        assert any(kind == "gem_status" for kind, _ in steps)
