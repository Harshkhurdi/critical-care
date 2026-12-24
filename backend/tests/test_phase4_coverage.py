from copy import deepcopy
import json

from sqlalchemy import text

from critical_app.database import database_engine
from critical_app.delivery_geography import classify_delivery
from critical_app.regional_quantities import breakdown
from tests.test_foundation import client, migrate, test_schema  # noqa: F401


def test_required_sources_and_regional_scan_distinguish_registry_from_observed_work(test_schema, client):
    migrate()
    with database_engine().begin() as conn:
        conn.exec_driver_sql("""
            INSERT INTO sources(key,name,url,region,status) VALUES
              ('gem','GeM','https://bidplus.gem.gov.in/all-bids',NULL,'unscanned'),
              ('hp-etenders','Himachal Pradesh eTenders','https://hptenders.gov.in/nicgep/app','himachal-pradesh','unscanned'),
              ('chandigarh-etenders','Chandigarh eTenders','https://etenders.chd.nic.in/nicgep/app','chandigarh','unscanned'),
              ('hpmscl','HPMSCL','https://hptenders.gov.in/nicgep/app','himachal-pradesh','manual_only');
        """)
    assert client.post("/scans", json={"mode": "quick", "regions": ["himachal-pradesh"]}).status_code == 422
    reply = client.post("/scans", json={"mode": "comprehensive", "regions": ["himachal-pradesh"]})
    assert reply.is_success, reply.text
    sources = {s["key"]: s["pages"] for s in reply.json()["scan"]["sources"] if s["pages_total"]}
    assert set(sources) == {"gem", "hp-etenders"}
    assert {p["key"].split(":")[1] for p in sources["gem"]} == {
        "regional-bilaspur", "regional-chamba", "regional-gmc-nahan", "regional-hamirpur",
        "regional-kangra", "regional-kullu", "regional-mandi", "regional-shimla", "regional-sirmaur",
    }
    assert any(p["key"].startswith("closing-week:") for p in sources["hp-etenders"])
    matrix = client.get("/coverage/sources")
    assert matrix.is_success, matrix.text
    rows = {row["key"]: row for row in matrix.json()["rows"]}
    assert rows["hp-etenders"]["automation"] == "implemented" and rows["hp-etenders"]["last_successful_validation"] is None
    assert rows["hpmscl"]["automation"] == "manual_only" and rows["hpmscl"]["captcha_observed"]
    assert rows["gmc-haldwani"]["automation"] == "unimplemented" and not rows["gmc-haldwani"]["registered"]


def test_official_delivery_pin_is_scoped_to_consignee_and_respects_conflicts():
    place = classify_delivery("Consignee, Morva Hadaf-389115", "Chandigarh")
    assert (place.status, place.state, place.district) == ("outside", "Gujarat", "Panchmahal")
    assert classify_delivery("Stores, Chandigarh 389115").status == "unknown"
    assert classify_delivery("Stores", "Morva Hadaf-389115").status == "unknown"
    assert classify_delivery("***********Sangrur").region_key == "punjab"
    assert classify_delivery("***********LEH").state == "Ladakh"


def test_regional_quantity_has_an_explicit_line_and_never_exceeds_the_total():
    label = "Transport Ventilators"
    def destination(location, quantity, region, status, row, *, item=label):
        return {"item_description": item, "address": f"Hospital {row}", "row": row, "location": location,
                "quantity": quantity, "geography": {"status": status, "region_key": region}}

    punjab = destination("Page 3", 8, "punjab", "verified", 1)
    record = {"description": label, "quantity": 46, "quantity_unit": "pieces", "digest": "a" * 64,
              "source_url": "https://bidplus.gem.gov.in/showbidDocument/1", "findings": {
                  "items": [{"description": label}, {"description": "Defibrillator"}],
                  "destinations": [punjab, deepcopy(punjab), destination("Page 4", 4, "jammu-and-kashmir", "verified", 1),
                                   destination("Page 4", 12, None, "outside", 2),
                                   destination("Page 5", 7, None, "unknown", 3),
                                   destination("Page 5", 25, "punjab", "verified", 4, item="Defibrillator")],
              }}
    eligible = {"punjab", "jammu-and-kashmir"}
    result = breakdown(record, eligible)
    assert result["total_quantity"] == 46 and result["verified_target_quantity"] == 12
    assert result["by_region"] == {"punjab": 8, "jammu-and-kashmir": 4}
    assert result["outside_quantity"] == 12 and result["unallocated_quantity"] == 22
    with_total_unknown = breakdown({**record, "quantity": None}, eligible)
    assert with_total_unknown["verified_target_quantity"] == 12
    assert with_total_unknown["unallocated_quantity"] is None
    record["findings"]["destinations"].append(destination("Page 6", 19, "punjab", "verified", 5))
    result = breakdown(record, eligible)
    assert result["verified_target_quantity"] is None and result["unallocated_quantity"] == 46


def test_matrix_retains_all_combinations_and_counts_only_scoped_pages(test_schema, client):
    migrate()
    with database_engine().begin() as conn:
        conn.exec_driver_sql("""
            INSERT INTO sources(key,name,url) VALUES ('gem','GeM','https://bidplus.gem.gov.in/all-bids');
            INSERT INTO scan_hosts(host) VALUES ('bidplus.gem.gov.in');
            INSERT INTO scans(mode,status) VALUES ('comprehensive','completed');
            INSERT INTO scan_sources(scan_id,source_key,supported) SELECT id,'gem',true FROM scans;
            INSERT INTO scan_pages(scan_id,source_key,page_key,page_number,url,host,status,completed_at,tender_ids)
            SELECT id,'gem',query,n,'https://bidplus.gem.gov.in/all-bids','bidplus.gem.gov.in','completed',now(),ARRAY[]::text[]
            FROM scans CROSS JOIN (VALUES ('deep:regional-buyer-punjab:w0:2026-11-25:2026-12-24:1',1),
                                         ('deep:category-keyword:w0:2026-11-25:2026-12-24:1',2)) AS p(query,n);
        """)
        # Use the exact query key configured by the adapter.
        from critical_app.adapters import gem
        query = next(query for query in gem.REGIONAL_QUERIES if query.form == "buyer-state" and query.parent == "PUNJAB")
        conn.exec_driver_sql("UPDATE scan_pages SET page_key=%s WHERE page_number=1",
                             (f"deep:regional-{query.key}:w0:2026-11-25:2026-12-24:1",))
    result = client.get("/coverage/matrix")
    assert result.is_success, result.text
    rows = result.json()["rows"]
    assert len({(r["region_key"], r["equipment_key"]) for r in rows}) == 30
    for row in rows:
        assert row["regional_pages_processed"] == (1 if row["region_key"] == "punjab" else 0)
        assert row["verified_active"] == row["verified_delivery"] == 0


def test_active_equipment_cells_require_delivery_of_the_same_line(test_schema, client):
    migrate()
    url = "https://bidplus.gem.gov.in/showbidDocument/1"
    digest = "e" * 64
    findings = {
        "items": [{"description": "Defibrillator"}, {"description": "Ventilator"}],
        "destinations": [
            {"item_description": "Defibrillator", "geography": {"status": "outside", "state": "Delhi"}},
            {"item_description": "Ventilator", "geography": {"status": "verified", "region_key": "punjab"}},
        ],
    }
    with database_engine().begin() as conn:
        conn.exec_driver_sql("INSERT INTO sources(key,name,url) VALUES ('gem','GeM','https://bidplus.gem.gov.in/all-bids')")
        tender = conn.execute(text("""INSERT INTO tenders(identity_namespace,official_id,title,source_key,url,review_state,
                procurement_status,deadline,deadline_verified,verification_at)
            VALUES ('gem','GEM/2026/B/1','Mixed equipment','gem',:url,'confirmed','open',now()+interval '1 day',true,now())
            RETURNING id"""), {"url": url}).scalar_one()
        params = {"id": tender, "url": url, "digest": digest, "findings": json.dumps(findings)}
        conn.execute(text("INSERT INTO document_files(digest,kind,bytes,findings) VALUES(:digest,'pdf',100,CAST(:findings AS jsonb))"), params)
        conn.execute(text("""INSERT INTO tender_documents(tender_id,digest,filename,source_url,provenance)
            VALUES(:id,:digest,'purchase.pdf',:url,'official_retrieval')"""), params)
        conn.execute(text("""INSERT INTO tender_regions(tender_id,region_key,evidence,evidence_url,automatically_verified)
            VALUES (:id,'punjab','Consignee delivery schedule',:url,true)"""), params)
        conn.execute(text("""INSERT INTO tender_items(tender_id,item_key,description,category_key,classification,evidence,evidence_url)
            SELECT :id,'doc:' || :digest || ':' || n,description,key,'confirmed','Official original',:url
            FROM (VALUES ('0','Defibrillator','DEFIBRILLATORS'),('1','Ventilator','VENTILATORS')) AS lines(n,description,key)"""), params)
    overview = client.get("/overview").json()
    assert overview["counts"]["active"] == 1, overview
    assert overview["tenders"][0]["verified_equipment_regions"] == {"VENTILATORS": ["punjab"]}
    matrix = client.get("/coverage/matrix").json()
    assert [row["equipment_key"] for row in matrix["rows"] if row["verified_active"]] == ["VENTILATORS"]
    with database_engine().begin() as conn:
        conn.execute(text("UPDATE tender_items SET classification='review' WHERE tender_id=:id AND category_key='VENTILATORS'"),
                     {"id": tender})
        conn.execute(text("""UPDATE document_files SET findings=findings #- '{destinations,0,item_description}'
            #- '{destinations,1,item_description}' WHERE digest=:digest"""), {"digest": digest})
    assert client.get("/overview").json()["counts"]["active"] == 0
    with database_engine().begin() as conn:
        conn.execute(text("UPDATE tender_regions SET automatically_verified=false WHERE tender_id=:id"), {"id": tender})
    assert client.get("/overview").json()["counts"]["active"] == 0


def test_assisted_capture_and_canary_do_not_replace_comprehensive_coverage(test_schema, client):
    from critical_app import scans
    migrate()
    with scans.transaction() as conn:
        conn.execute("INSERT INTO sources(key,name,url) VALUES ('hp-etenders','HP eTenders','https://hptenders.gov.in/nicgep/app')")
        page = scans.adapters()["hp-etenders"].plan()[0]
        original = scans.start_scan(conn, 'comprehensive', page_plan={"hp-etenders": [page]})
        conn.execute("UPDATE scan_pages SET status='failed',attempts=1,error_code='TIMEOUT' WHERE scan_id=%s", (original,))
        scans.settle(conn, original, 'queued')
        for mode, marker in (("comprehensive", scans.ASSISTED_SCAN_MARKER), ("quick", "canary_scan")):
            capture = conn.execute("""
                INSERT INTO scans(mode,status,finished_at) VALUES(%s,'completed',clock_timestamp()) RETURNING id
            """, (mode,)).fetchone()[0]
            conn.execute("INSERT INTO scan_sources SELECT %s,key,key='hp-etenders' FROM sources", (capture,))
            conn.execute("""
                INSERT INTO scan_pages(scan_id,source_key,page_key,page_number,url,host,status,attempts,completed_at,observation_count)
                VALUES(%s,'hp-etenders',%s,%s,%s,%s,'completed',1,clock_timestamp(),1)
            """, (capture, page.key, page.number, page.url, scans.scan_request_host("hp-etenders", page)))
            scans.event(conn, capture, marker, "Bounded observation fixture.")
    coverage = client.get("/coverage/sources")
    assert coverage.is_success, coverage.text
    row = next(r for r in coverage.json()["rows"] if r["key"] == "hp-etenders")
    assert row["remaining_pages"] == 1
    assert row["last_successful_validation"] is None
    matrix = client.get("/coverage/matrix")
    assert matrix.is_success, matrix.text
    assert matrix.json()["scope_scan"]["id"] == str(original)
