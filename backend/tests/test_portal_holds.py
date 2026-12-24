from datetime import datetime, timedelta, timezone
from io import StringIO
from uuid import uuid4

from alembic import command
from alembic.config import Config
from psycopg.types.json import Jsonb
import pytest

from critical_app import auto_verify
from critical_app.adapters import ADAPTERS, FetchError, FetchedPage
from critical_app.adapters.hll import PAGES as HLL_PAGES
from critical_app.database import database_engine
from critical_app.portal_route_policy import authorized_route
from critical_app.scans import ScanConflict, mode_plans, read_scan, start_scan, transaction
from critical_app.scans_worker import claim_page, fail_page, process_one
from critical_app.verification_recovery import eligible_stages, verification_operation
from tests.test_foundation import client, migrate, test_schema  # noqa: F401


def test_portal_hold_migration_sql_requires_route_provenance_and_keeps_host_gates():
    output = StringIO()
    command.upgrade(Config("alembic.ini", output_buffer=output),
                    "0043_submission_safety:0044_portal_listing_holds", sql=True)
    sql = output.getvalue()
    assert "e.kind='route_restricted'" in sql
    assert "e.attempt BETWEEN 1 AND p.attempts" in sql
    assert "e.http_status IN (200,403)" in sql
    assert "UPDATE scan_hosts" not in sql


def test_legacy_host_denials_survive_portal_hold_migration(test_schema):
    config = Config("alembic.ini")
    command.upgrade(config, "0043_submission_safety")
    cases = [
        ("legal", "page_failed", 451),
        ("robots", "page_failed", 403),
        ("unknown", "page_failed", None),
        ("contradictory", "route_restricted", 451),
        ("specific", "route_restricted", 403),
    ]
    with transaction() as conn:
        scan, = conn.execute("INSERT INTO scans(mode,status) VALUES ('quick','failed') RETURNING id").fetchone()
        for source, kind, status in cases:
            host = source + ".invalid"
            url = "https://" + host + "/tenders"
            conn.execute("INSERT INTO sources(key,name,url) VALUES (%s,%s,%s)", (source, source, url))
            conn.execute("INSERT INTO scan_hosts(host,block_code) VALUES (%s,'ACCESS_DENIED')", (host,))
            conn.execute("INSERT INTO scan_sources VALUES (%s,%s,true)", (scan, source))
            conn.execute("""
                INSERT INTO scan_pages(scan_id,source_key,page_key,page_number,url,host,status,attempts,error_code,http_status)
                VALUES (%s,%s,'tenders',1,%s,%s,'failed',1,'ACCESS_DENIED',%s)
            """, (scan, source, url, host, status))
            conn.execute("""
                INSERT INTO scan_events(scan_id,source_key,page_number,kind,detail,error_code,http_status,attempt)
                VALUES (%s,%s,1,%s,'Recorded refusal.','ACCESS_DENIED',%s,1)
            """, (scan, source, kind, status))
    command.upgrade(config, "0044_portal_listing_holds")
    with transaction(snapshot=True) as conn:
        assert set(conn.execute("SELECT host,block_code FROM scan_hosts").fetchall()) == {
            (source + ".invalid", "ACCESS_DENIED") for source, _, _ in cases
        }
        assert conn.execute("SELECT source_key,page_key,method,block_code FROM portal_listing_holds").fetchall() == [
            ("specific", "tenders", "GET", "ACCESS_DENIED"),
        ]
        assert not authorized_route(conn, host="specific.invalid", source_key="specific", page_key="other",
                                    url="https://specific.invalid/other")


HLL_TEST_REFERENCE = "HLL/FIXTURE/1"
HLL_TEST_DETAIL = HLL_PAGES[0].url + "/view/reference/" + "a" * 33


def hll_checkpoint(*, age=timedelta(), detail=False):
    checkpoint = {
        "version": 1, "url": HLL_PAGES[0].url, "reference": HLL_TEST_REFERENCE,
        "started_at": (datetime.now(timezone.utc) - age).isoformat(),
        "page": 2, "detail": 0, "fingerprints": ["a" * 64], "matches": [],
    }
    if detail:
        checkpoint.update(page=None, matches=[{
            "notice_url": HLL_TEST_DETAIL, "listing_title": "Test notice", "institution_reference": HLL_TEST_REFERENCE,
        }])
    return checkpoint


def queue_hll_page_two_verification(conn, checkpoint=None):
    listing = HLL_PAGES[0].url
    conn.execute("INSERT INTO sources(key,name,url) VALUES ('hll','HLL',%s)", (listing,))
    tender, = conn.execute("""
        INSERT INTO tenders(identity_namespace,official_id,title,source_key,url)
        VALUES ('hll',%s,'Test tender','hll',%s) RETURNING id
    """, (HLL_TEST_REFERENCE, listing)).fetchone()
    job, = conn.execute("""
        INSERT INTO verification_jobs(tender_id,action,initialized) VALUES (%s,'verify',true) RETURNING id
    """, (tender,)).fetchone()
    conn.execute("""
        INSERT INTO verification_steps(job_id,kind,url,continuation) VALUES (%s,'hll_listing',%s,%s)
    """, (job, listing, Jsonb(checkpoint if checkpoint is not None else hll_checkpoint())))
    return tender


@pytest.mark.parametrize("detail", [False, True])
def test_expired_hll_checkpoint_identifies_hold_but_cannot_be_claimed(detail):
    first, second = HLL_PAGES[:2]
    operation = ("verification:hll_listing", HLL_TEST_DETAIL, "GET") if detail else (second.key, second.url, "GET")
    args = "hll_listing", first.url, HLL_TEST_REFERENCE, hll_checkpoint(age=timedelta(minutes=15), detail=detail)
    assert verification_operation(*args, allow_expired=True) == operation
    with pytest.raises(FetchError) as exc:
        verification_operation(*args)
    assert exc.value.error_code == "RESULT_SET_CHANGED"


@pytest.mark.parametrize("detail", [False, True])
def test_hll_recovery_checks_saved_operation_and_rechecks_first_page_under_claim(test_schema, detail):
    migrate()
    first, second = HLL_PAGES[:2]
    blocked_key, blocked_url = ("verification:hll_listing", HLL_TEST_DETAIL) if detail else (second.key, second.url)
    host = "www.lifecarehll.com"
    with transaction() as conn:
        tender = queue_hll_page_two_verification(conn, hll_checkpoint(age=timedelta(minutes=15), detail=detail))
        conn.execute("UPDATE verification_jobs SET state='blocked',error_code='ACCESS_DENIED'")
        conn.execute("UPDATE verification_steps SET state='blocked',code='ACCESS_DENIED'")
        conn.execute("INSERT INTO scan_hosts(host) VALUES (%s)", (host,))
        conn.execute("""
            INSERT INTO portal_listing_holds(host,source_key,page_key,url,method,block_code,cooldown_until)
            VALUES (%s,'hll',%s,%s,'GET','ACCESS_DENIED',now()+interval '15 minutes')
        """, (host, blocked_key, blocked_url))

    diagnostics = {}
    with database_engine().connect() as conn:
        assert eligible_stages(conn, tender, diagnostics=diagnostics) == []
    assert diagnostics[tender][0]["reason"] == "ACCESS_DENIED"
    assert diagnostics[tender][0]["next_allowed"] is not None

    with transaction() as conn:
        conn.execute("UPDATE portal_listing_holds SET cooldown_until=now()-interval '1 second'")
    request = auto_verify.VerificationRequest(action="retry_failures", tender_id=tender)
    assert auto_verify.enqueue(request) == {"eligible": 1, "queued": 1}
    with transaction() as conn:
        conn.execute("""
            INSERT INTO portal_listing_holds(host,source_key,page_key,url,method,block_code,cooldown_until)
            VALUES (%s,'hll',%s,%s,'GET','CAPTCHA_REQUIRED',now()+interval '30 minutes')
        """, (host, first.key, first.url))
    assert auto_verify.claim() == {}
    with transaction(snapshot=True) as conn:
        assert conn.execute("""
            SELECT code,measured_attempts,continuation FROM verification_steps ORDER BY id DESC LIMIT 1
        """).fetchone() == ("CAPTCHA_REQUIRED", 0, None)


def test_hll_scanner_hold_blocks_verification_of_the_same_get(test_schema):
    migrate()
    page = HLL_PAGES[1]
    with transaction() as conn:
        queue_hll_page_two_verification(conn)
        start_scan(conn, "deep", page_plan={"hll": [page]})
    claim = claim_page(uuid4())
    assert claim.page_key == page.key
    assert fail_page(claim, "ACCESS_DENIED", "Register page refused.", http=403)
    assert auto_verify.claim() == {}
    with transaction(snapshot=True) as conn:
        assert conn.execute("SELECT code,measured_attempts FROM verification_steps").fetchone() == ("ACCESS_DENIED", 0)


def test_hll_verifier_hold_blocks_scanner_of_the_same_get(test_schema, monkeypatch, tmp_path):
    migrate()
    monkeypatch.setenv("CRITICALCARE_RUNTIME_DIR", str(tmp_path))
    first, second = HLL_PAGES[:2]
    with transaction() as conn:
        queue_hll_page_two_verification(conn)

    def refused(url, reference, continuation):
        assert auto_verify.hll_lookup_unit(url, reference, continuation) == (second.key, second.url)
        raise FetchError("ACCESS_DENIED", "Register page refused.", http_status=403)

    monkeypatch.setattr(auto_verify, "advance_hll_listing", refused)
    assert auto_verify.run_one_verification()
    with transaction() as conn:
        assert conn.execute("""
            SELECT source_key,page_key,url,method,block_code FROM portal_listing_holds
        """).fetchall() == [("hll", second.key, second.url, "GET", "ACCESS_DENIED")]
        run = start_scan(conn, "deep", page_plan={"hll": [first, second]})
        assert conn.execute("""
            SELECT page_key,status,error_code FROM scan_pages WHERE scan_id=%s ORDER BY page_number
        """, (run,)).fetchall() == [(first.key, "pending", None), (second.key, "failed", "ACCESS_DENIED")]


@pytest.mark.parametrize("method,allowed", [("GET", False), ("POST", True)])
def test_old_hll_verifier_hold_applies_only_to_the_same_register_url_and_method(test_schema, method, allowed):
    migrate()
    first, second = HLL_PAGES[:2]
    host = "www.lifecarehll.com"
    with transaction() as conn:
        conn.execute("INSERT INTO scan_hosts(host) VALUES (%s)", (host,))
        conn.execute("""
            INSERT INTO portal_listing_holds(host,source_key,page_key,url,method,block_code,cooldown_until)
            VALUES (%s,'hll','verification:hll_listing',%s,%s,'ACCESS_DENIED',now()+interval '30 minutes')
        """, (host, second.url, method))
        assert authorized_route(conn, host=host, source_key="hll", page_key=first.key, url=first.url)
        assert authorized_route(conn, host=host, source_key="hll", page_key=second.key, url=second.url) is allowed


def held_portal():
    adapter = ADAPTERS["cppp"]
    other = ADAPTERS["cppp-epublish"]
    page = adapter.plan()[0]
    sibling = other.plan()[0]
    host = "eprocure.gov.in"
    with transaction() as conn:
        for item, selected in ((adapter, page), (other, sibling)):
            conn.execute("INSERT INTO sources(key,name,url) VALUES (%s,%s,%s)",
                         (item.source, item.source, selected.url))
        conn.execute("INSERT INTO scan_hosts(host,block_code) VALUES (%s,'ACCESS_DENIED')", (host,))
        run = start_scan(conn, "quick", page_plan={adapter.source: [page], other.source: [sibling]})
    request = {"scan_id": str(run), "source_key": adapter.source, "page_key": page.key,
               "permission_url": "https://eprocure.gov.in/public-access-authorization",
               "permission_summary": "Publisher confirmed automated read-only access to the exact reviewed listing.",
               "publisher_permission_confirmed": True}
    return host, adapter, page, other, sibling, run, request


def test_revalidation_is_permission_gated_and_scoped_to_one_route(test_schema, client, monkeypatch):
    migrate()
    host, adapter, page, other, sibling, run, request = held_portal()
    calls = []

    def listing(spec):
        calls.append(spec)
        return FetchedPage([], 1024, "a" * 64, spec)

    monkeypatch.setattr(adapter, "fetch", listing)
    path = f"/portal-holds/{host}/revalidate"
    assert client.post(path, json={**request, "publisher_permission_confirmed": False}).status_code == 422
    assert client.post(path, json={**request, "page_key": "foreign"}).status_code == 404
    assert calls == []
    response = client.post(path, json=request)
    assert response.status_code == 200, response.text
    assert response.json()["validated"] is True
    assert calls == [page]
    with transaction() as conn:
        # The ten-minute review limit must still apply after the shorter host pacing delay.
        conn.execute("UPDATE scan_hosts SET next_allowed=NULL WHERE host=%s", (host,))
        assert conn.execute("SELECT block_code FROM scan_hosts WHERE host=%s", (host,)).fetchone() == ("ACCESS_DENIED",)
        assert authorized_route(conn, host=host, source_key=adapter.source, page_key=page.key, url=page.url)
        assert not authorized_route(conn, host=host, source_key=other.source, page_key=sibling.key, url=sibling.url)
        state = {s["key"]: s for s in read_scan(conn, run)["scan"]["sources"]}
        assert state[adapter.source]["can_retry"] and not state[other.source]["can_retry"]
    repeat = client.post(path, json=request)
    assert repeat.status_code == 409 and "recent portal revalidation" in repeat.json()["detail"]
    assert calls == [page]
    report = client.get("/portal-holds")
    assert report.status_code == 200, report.text
    assert sum(route["allowed"] for route in report.json()["holds"][0]["routes"]) == 1
    scopes = {(r["source_key"], r["page_key"]): r for r in report.json()["nic_routes"]}
    assert scopes[(adapter.source, page.key)]["hold_reason"] is None
    assert scopes[(other.source, sibling.key)]["hold_reason"] == "ACCESS_DENIED"
    assert scopes[("jk-etenders", "latest-home")]["method"] == "POST"


def test_revalidation_cannot_bypass_an_independent_listing_hold(test_schema, client, monkeypatch):
    migrate()
    host, adapter, page, _, _, _, request = held_portal()
    monkeypatch.setattr(adapter, "fetch", lambda spec: pytest.fail("A held listing must not be fetched."))
    with transaction() as conn:
        conn.execute("""
            INSERT INTO portal_listing_holds(host,source_key,page_key,url,method,block_code,cooldown_until)
            VALUES (%s,%s,%s,%s,'GET','CAPTCHA_REQUIRED',now()+interval '30 minutes')
        """, (host, adapter.source, page.key, page.url))
    response = client.post(f"/portal-holds/{host}/revalidate", json=request)
    assert response.status_code == 409 and "independent access hold" in response.json()["detail"]
    with transaction(snapshot=True) as conn:
        assert conn.execute("SELECT count(*) FROM portal_route_revalidations").fetchone() == (0,)
        assert conn.execute("SELECT block_code,lease_token FROM scan_hosts").fetchone() == ("ACCESS_DENIED", None)
        assert conn.execute("SELECT block_code,cleared_at FROM portal_listing_holds").fetchone() == ("CAPTCHA_REQUIRED", None)


def test_denied_revalidation_retains_original_hold(test_schema, client, monkeypatch):
    migrate()
    host, adapter, _, _, _, _, request = held_portal()

    def challenged(page):
        raise FetchError("CAPTCHA_REQUIRED", "The route requests human verification.")

    monkeypatch.setattr(adapter, "fetch", challenged)
    result = client.post(f"/portal-holds/{host}/revalidate", json=request)
    assert result.status_code == 200 and result.json()["validated"] is False
    with transaction(snapshot=True) as conn:
        assert conn.execute("SELECT block_code FROM scan_hosts WHERE host=%s", (host,)).fetchone() == ("ACCESS_DENIED",)
        assert conn.execute("SELECT state,error_code FROM portal_route_revalidations").fetchone() == ("failed", "CAPTCHA_REQUIRED")


def test_disabled_jammu_stays_out_of_plans_and_preserves_history(test_schema, client):
    from critical_app.adapters.aiims_jammu import HOST, PAGES

    migrate()
    with transaction() as conn:
        page = PAGES[0]
        conn.execute("INSERT INTO sources(key,name,url) VALUES ('aiims-jammu','Jammu archive',%s)", (page.url,))
        conn.execute("""INSERT INTO source_observations(source_key,listing_url,observation_key,payload,content_hash)
            VALUES ('aiims-jammu',%s,'old','{"listing_title":"Retained old notice"}','proof')""", (page.url,))
        assert "aiims-jammu" not in ADAPTERS
        for opt_in in (True, False):
            conn.execute("UPDATE sources SET direct_opt_in=%s WHERE key='aiims-jammu'", (opt_in,))
            assert "aiims-jammu" not in mode_plans(conn, "quick")
            with pytest.raises(ScanConflict, match="Direct retrieval"):
                start_scan(conn, "quick", page_plan={"aiims-jammu": [page]})
        assert "aiims-jammu" not in mode_plans(conn, "comprehensive")
        assert conn.execute("SELECT count(*) FROM scans").fetchone() == (0,)

        # A pre-existing pending page must be closed without contacting the publisher.
        run, = conn.execute("INSERT INTO scans(mode,status) VALUES ('quick','queued') RETURNING id").fetchone()
        conn.execute("INSERT INTO scan_hosts(host) VALUES (%s)", (HOST,))
        conn.execute("INSERT INTO scan_sources VALUES (%s,'aiims-jammu',true)", (run,))
        conn.execute("""
            INSERT INTO scan_pages(scan_id,source_key,page_key,page_number,url,host)
            VALUES (%s,'aiims-jammu',%s,%s,%s,%s)
        """, (run, page.key, page.number, page.url, HOST))
    assert not process_one(uuid4())
    with transaction(snapshot=True) as conn:
        assert conn.execute("SELECT content_hash FROM source_observations").fetchall() == [("proof",)]
        result = read_scan(conn, run)["scan"]
        assert result["status"] == "failed"
        saved = result["sources"][0]["pages"][0]
        assert (saved["error_code"], saved["attempts"]) == ("USER_DISABLED", 0)
        assert not saved["can_retry"] and not saved["can_continue"]
        assert [e["error_code"] for e in result["events"] if e["kind"] == "access_blocked"] == ["USER_DISABLED"]
    status = client.get("/coverage/sources").json()
    assert next(row for row in status["rows"] if row["key"] == "aiims-jammu")["classification"] == "user_disabled"


def test_nic_route_inventory_covers_current_entries_without_session_urls():
    from critical_app.adapters.nic_endpoints import PORTALS
    from critical_app.portal_holds import nic_checkpoints

    entries = nic_checkpoints()
    assert len({row["host"] for row in entries}) == 7
    assert {row["source_key"] for row in entries if row["page_key"] == "latest-home"} == set(PORTALS)
    assert len({(row["source_key"], row["page_key"]) for row in entries}) == len(entries)
    for row in entries:
        assert row["url"].startswith(PORTALS[row["source_key"]])
        assert "session=" not in row["url"] and "sp=" not in row["url"]


@pytest.mark.parametrize("code", ["LEGAL_ACCESS_DENIED", "AUTH_REQUIRED", "ROBOTS_DISALLOWED"])
def test_harder_publisher_policy_ends_route_revalidation(test_schema, client, monkeypatch, code):
    migrate()
    host, adapter, _, _, _, _, request = held_portal()

    def restricted(page):
        raise FetchError(code, "Publisher restriction.")

    monkeypatch.setattr(adapter, "fetch", restricted)
    result = client.post(f"/portal-holds/{host}/revalidate", json=request)
    assert result.json()["error_code"] == code
    report = client.get("/portal-holds").json()
    assert report["holds"][0]["block_code"] == code
    assert not any(row["supports_revalidation"] for row in report["holds"][0]["routes"])
    assert all(row["hold_reason"] == code for row in report["nic_routes"] if row["host"] == host)
