import os
from uuid import uuid4

import pytest
from alembic import command
from alembic.config import Config
from fastapi.testclient import TestClient
from sqlalchemy import create_engine, text
from sqlalchemy.engine import make_url
from sqlalchemy.exc import IntegrityError

from critical_app.database import database_engine, database_url
from critical_app.main import app


@pytest.fixture
def client():
    with TestClient(app, base_url="http://127.0.0.1") as api:
        yield api


@pytest.fixture
def test_schema(monkeypatch):
    raw_url = os.getenv("TEST_DATABASE_URL")
    if not raw_url:
        pytest.skip("Set TEST_DATABASE_URL to the dedicated local criticalcare_test database.")
    if make_url(raw_url).database != "criticalcare_test":
        pytest.fail("Integration tests require the dedicated criticalcare_test database.")
    monkeypatch.setenv("DATABASE_URL", raw_url)
    engine = create_engine(database_url())
    schema = "test_" + uuid4().hex
    with engine.begin() as conn:
        assert conn.exec_driver_sql("SELECT current_database()").scalar_one() == "criticalcare_test"
        conn.exec_driver_sql(f'CREATE SCHEMA "{schema}"')
    monkeypatch.setenv("PGOPTIONS", f"-c search_path={schema}")
    database_engine.cache_clear()
    try:
        yield
    finally:
        if database_engine.cache_info().currsize:
            database_engine().dispose()
            database_engine.cache_clear()
        with engine.begin() as conn:
            conn.exec_driver_sql(f'DROP SCHEMA "{schema}" CASCADE')
        engine.dispose()


def migrate():
    command.upgrade(Config("alembic.ini"), "head")


@pytest.mark.parametrize("url", [
    "sqlite:///criticalcare", "postgresql://remote.invalid/criticalcare",
    "postgresql:///criticalcare?host=remote.invalid", "postgresql:///criticalcare?service=external",
])
def test_database_config_is_local_only(monkeypatch, url):
    monkeypatch.setenv("DATABASE_URL", url)
    with pytest.raises(ValueError):
        database_url()


def test_api_rejects_unknown_host(client):
    assert client.get("/health", headers={"Host": "external.invalid"}).status_code == 400


def test_unavailable_database_does_not_return_zero_counts(monkeypatch, client):
    monkeypatch.setenv("DATABASE_URL", "postgresql:///criticalcare?host=/no-such-criticalcare-socket")
    database_engine.cache_clear()
    health = client.get("/health").json()
    assert health["status"] == "degraded"
    assert any(c["name"] == "PostgreSQL" and c["status"] == "failed" for c in health["checks"])
    assert client.get("/overview").status_code == 503


def test_registry_and_migration_readiness(test_schema, client):
    assert client.get("/overview").status_code == 503
    migrate()
    migrate()
    result = client.get("/overview")
    assert result.status_code == 200, result.text
    overview = result.json()
    assert len(overview["categories"]) == 5 and len(overview["regions"]) == 6
    assert set(overview["counts"].values()) == {0}
    assert overview["tenders"] == [] and overview["sources"] == []
    assert client.get("/health").json()["status"] == "degraded"
    with database_engine().begin() as conn:
        conn.execute(text("INSERT INTO sources(key,name,url) VALUES('test','Test source','https://example.invalid/')"))
    health = client.get("/health").json()
    assert health["status"] == "degraded"
    assert health["data_available"]
    assert health["worker_readiness"] == "unavailable" and health["scanning_readiness"] == "unavailable"
    assert any(c["name"] == "Source registry" and c["status"] == "ready" for c in health["checks"])


def test_readiness_and_coverage_use_hites_request_host_and_opt_in(test_schema, client):
    from critical_app.source_capabilities import read_route_checks
    from critical_app.source_requirements import read_source_activity

    migrate()
    with database_engine().begin() as conn:
        conn.exec_driver_sql("""
            INSERT INTO sources(key,name,url,status) VALUES
                ('hites','HITES','https://hllhites.com/tenders/tender','unscanned'),
                ('aiims-bathinda','AIIMS Bathinda','https://aiimsbathinda.edu.in/ProcurementTypes.aspx','unscanned');
            INSERT INTO scan_workers VALUES (gen_random_uuid(),now());
            INSERT INTO scan_hosts(host,block_code) VALUES ('api.hllhites.com','ROBOTS_DISALLOWED');
        """)
    health = client.get("/health").json()
    assert health["data_available"] and health["worker_readiness"] == "ready"
    assert health["scanning_readiness"] == "unavailable"
    scan = client.post("/scans", json={"mode": "quick"})
    assert scan.is_success, scan.text
    with database_engine().begin() as conn:
        assert not read_source_activity(conn)["hites"]["can_resume"]
        assert all(row["block_code"] == "ROBOTS_DISALLOWED"
                   for key, rows in read_route_checks(conn).items() if key[0] == "hites" for row in rows)
        conn.exec_driver_sql("UPDATE scan_hosts SET block_code=NULL WHERE host='api.hllhites.com'")
    assert client.get("/health").json()["scanning_readiness"] == "ready"


def test_confirmed_metrics_require_device_destination_and_verified_deadline(test_schema, client):
    migrate()
    with database_engine().begin() as conn:
        conn.exec_driver_sql("""
            INSERT INTO sources(key,name,url) VALUES('test','Test source','https://example.invalid/');
            INSERT INTO tenders(identity_namespace,official_id,title,source_key,url,deadline,
                                review_state,procurement_status,deadline_verified,verification_at)
            SELECT 'test', id, 'Test record', 'test','https://example.invalid/notice',
                   now() + days * interval '1 day', review, procurement, verified,now() FROM (VALUES
                    ('3day',2,'confirmed','open',true), ('7day',6,'confirmed','open',true),
                    ('14day',13,'confirmed','open',true), ('late',20,'confirmed','open',true),
                    ('expired',-1,'confirmed','open',true), ('cancelled',2,'confirmed','cancelled',true),
                    ('review',2,'review','open',true), ('no-region',2,'confirmed','open',true),
                    ('no-item',2,'confirmed','open',true), ('date-uncertain',2,'confirmed','open',false),
                    ('excluded',2,'excluded','open',true)
                   ) AS cases(id,days,review,procurement,verified);
            INSERT INTO tender_items(tender_id,item_key,description,category_key,classification,evidence,evidence_url)
            SELECT t.id, line.key, 'Example BOQ item', 'VENTILATORS', 'confirmed',
                   'Example equipment line', 'https://example.invalid/boq'
            FROM tenders t CROSS JOIN (VALUES ('line 1'),('line 2')) AS line(key)
            WHERE t.official_id <> 'no-item';
            INSERT INTO tender_regions(tender_id,region_key,evidence,evidence_url)
            SELECT id, 'punjab','Example consignee','https://example.invalid/boq'
            FROM tenders WHERE official_id <> 'no-region';
            UPDATE tenders SET deadline=now()+interval '12 hours' WHERE official_id='3day';
        """)
    data = client.get("/overview").json()
    assert data["counts"] == {"active": 4, "closing_24h": 1, "closing_3": 1, "closing_7": 2, "closing_14": 3, "review": 1}
    assert data["categories"][0]["active"] == 4
    assert data["regions"][0]["active"] == 4
    rows = {row["id"]: row for row in data["tenders"]}
    assert rows["expired"]["status"] == "closed"
    assert rows["no-region"]["status"] == "unverified"
    assert rows["review"]["status"] == "review"
    assert rows["excluded"]["buckets"] == ["excluded"]
    assert data["buckets"]["discovered"] == len(rows) - 1
    assert data["buckets"]["verified_active"] == 4


def test_raw_observation_idempotency_and_required_provenance(test_schema):
    migrate()
    with database_engine().begin() as conn:
        conn.exec_driver_sql("INSERT INTO sources(key,name,url) VALUES('s','Source','https://example.invalid/')")
        insert = """
            INSERT INTO source_observations(source_key,listing_url,observation_key,payload,content_hash)
            VALUES ('s','https://example.invalid/list','row-a','{"title":"Example"}','digest')
            ON CONFLICT (source_key,observation_key,content_hash) DO NOTHING
        """
        conn.exec_driver_sql(insert)
        conn.exec_driver_sql(insert)
        assert conn.exec_driver_sql("SELECT payload ->> 'title' FROM source_observations").scalars().all() == ["Example"]
        uid = conn.exec_driver_sql("""
            INSERT INTO tenders(identity_namespace,official_id,title,source_key,url)
            VALUES ('s','a','Test','s','https://example.invalid/a') RETURNING id
        """).scalar_one()
        with pytest.raises(IntegrityError), conn.begin_nested():
            conn.execute(text("""
                INSERT INTO tender_items(tender_id,item_key,description,category_key,classification)
                VALUES (:uid,'one','Device','VENTILATORS','confirmed')
            """), {"uid": uid})


def test_tender_evidence_exposes_listing_and_item_provenance(test_schema, client):
    migrate()
    with database_engine().begin() as conn:
        conn.exec_driver_sql("INSERT INTO sources(key,name,url) VALUES('s','Source','https://example.invalid/')")
        tender_id = conn.exec_driver_sql("""
            INSERT INTO tenders(identity_namespace,official_id,title,source_key,url)
            VALUES ('s','a','Test','s','https://example.invalid/a') RETURNING id
        """).scalar_one()
        conn.execute(text("""
            INSERT INTO tender_items(tender_id,item_key,description,category_key,classification,evidence,evidence_url)
            VALUES (:id,'one','Ventilator','VENTILATORS','review','Listing title','https://example.invalid/list')
        """), {"id": tender_id})
        conn.execute(text("""
            INSERT INTO source_observations(source_key,listing_url,observation_key,payload,content_hash,tender_id)
            VALUES ('s','https://example.invalid/list','row-a',
                '{"url":"https://example.invalid/a","linked_notices":[
                    {"label":"Corrigendum","url":"https://example.invalid/correction"}, null]}',
                'digest',:id)
        """), {"id": tender_id})

    response = client.get(f"/tenders/{tender_id}/evidence")
    assert response.status_code == 200
    data = response.json()
    assert data["items"][0]["classification"] == "review"
    assert data["items"][0]["evidence"] == "Listing title"
    assert data["regions"] == []
    assert data["observations"][0]["linked_notices"] == [
        {"label": "Corrigendum", "url": "https://example.invalid/correction"},
    ]
    assert client.get(f"/tenders/{uuid4()}/evidence").status_code == 404
