from uuid import UUID

from sqlalchemy import text

from critical_app.database import database_engine
from tests.test_foundation import client, migrate, test_schema  # noqa: F401


def setup_catalog():
    migrate()
    with database_engine().begin() as conn:
        conn.exec_driver_sql("""
            INSERT INTO sources(key,name,url,region,status) VALUES
              ('gem','GeM','https://bidplus.gem.gov.in/all-bids',NULL,'unscanned'),
              ('hites','HITES','https://hllhites.com/tenders/tender',NULL,'unscanned'),
              ('punjab-eproc','Punjab eProcurement','https://eproc.punjab.gov.in/nicgep/app','punjab','unscanned'),
              ('haryana-etenders','Haryana eTenders','https://etenders.hry.nic.in/nicgep/app','haryana','unscanned'),
              ('cppp','CPPP','https://eprocure.gov.in/eprocure/app',NULL,'unscanned')
        """)


def preview(client, *regions, mode="comprehensive"):
    result = client.get("/scans/plan", params=[("mode", mode), *(("regions", region) for region in regions)])
    assert result.is_success, result.text
    return result.json()


def test_regional_previews_select_reviewed_institutions_and_preserve_exact_options(test_schema, client):
    setup_catalog()
    punjab = preview(client, "punjab")
    sources = {source["key"]: source for source in punjab["sources"]}
    assert set(sources) == {"gem", "hites", "punjab-eproc"}
    queries = {query["key"]: query for query in sources["gem"]["queries"]}
    assert {"bbmb", "tata-memorial-centre", "esic", "esic-alternate", "pgimer-chandigarh",
            "punjab-health-systems", "firozpur", "ferozepur", "jalandhar", "rupnagar"} <= queries.keys()
    assert {"aiims", "hll-lifecare", "hites", "icmr", "icu-ventilators-v2", "gmch-chandigarh"}.isdisjoint(queries)
    assert queries["bbmb"]["applicable_regions"] == ["punjab"]
    assert queries["bbmb"]["windows"][0]["fields"] == {
        "searchType": "ministry-search", "ministry": "Ministry of Power",
        "buyerState": "", "organization": "BHAKRA BEAS MANAGEMENT BOARD", "department": "",
        "bidEndFromMin": queries["bbmb"]["windows"][0]["from"],
        "bidEndToMin": queries["bbmb"]["windows"][0]["through"], "page": 1,
    }
    assert queries["firozpur"]["windows"][0]["fields"]["city_name_con"] == "FIROZPUR"
    assert queries["ferozepur"]["windows"][0]["fields"]["city_name_con"] == "FEROZEPUR"
    assert any("Punjab Institute of Liver and Biliary Sciences" in buyer
               for page in sources["punjab-eproc"]["page_scopes"] for buyer in page["buyers"])
    assert any(row["key"] == "cppp" and row["reason"] for row in punjab["excluded"])
    assert any(row["key"] == "gem:aiims" and row["reason"] for row in punjab["excluded"])

    multiple = preview(client, "punjab", "chandigarh", "haryana", "punjab")
    assert multiple["regions"] == ["punjab", "chandigarh", "haryana"]
    gem_pages = next(source for source in multiple["sources"] if source["key"] == "gem")
    all_keys = [query["key"] for query in gem_pages["queries"]]
    assert all_keys.count("pgimer-chandigarh") == all_keys.count("esic") == all_keys.count("esic-alternate") == 1
    assert "gmch-chandigarh" in all_keys and "haryana-medical-education" in all_keys
    assert multiple["plan_key"] == preview(client, "haryana", "chandigarh", "punjab")["plan_key"]

    for region, expected in (("chandigarh", {"pgimer-chandigarh", "esic", "esic-alternate"}),
                             ("haryana", {"esic", "esic-alternate"}),
                             ("himachal-pradesh", set())):
        planned = next(source for source in preview(client, region)["sources"] if source["key"] == "gem")
        ministry = {query["key"] for query in planned["queries"] if query["form"] == "ministry"}
        assert ministry == expected
    with database_engine().begin() as conn:
        assert conn.exec_driver_sql("SELECT count(*) FROM scans").scalar_one() == 0


def test_preview_and_queued_checkpoints_match_and_show_saved_context(test_schema, client):
    setup_catalog()
    with database_engine().begin() as conn:
        conn.exec_driver_sql("INSERT INTO scan_hosts(host,block_code) VALUES('bidplus.gem.gov.in','ROBOTS_DENIED')")
    plan = preview(client, "punjab")
    sources = {source["key"]: source for source in plan["sources"]}
    gem = sources["gem"]
    held = gem["holds"][0]
    assert (held["host"], held["block_code"], len(held["checkpoints"])) == (
        "bidplus.gem.gov.in", "ROBOTS_DENIED", gem["starting_pages"],
    )
    assert gem["revalidated_checkpoints"] == [] and gem["completed_checkpoints"] == []
    assert plan["active_scan"] is None
    stale = client.post("/scans", json={"mode": "comprehensive", "regions": ["punjab"], "plan_key": "a" * 64})
    assert stale.status_code == 409
    launched = client.post("/scans", json={"mode": "comprehensive", "regions": ["punjab"], "plan_key": plan["plan_key"]})
    assert launched.is_success, launched.text
    run = launched.json()["scan"]
    assert run["pages_total"] == plan["starting_pages"]
    posted = {source["key"]: source["pages"] for source in run["sources"] if source["pages_total"]}
    for key, pages in posted.items():
        assert {(p["key"], p["url"]) for p in pages} == {
            (p["key"], p["url"]) for p in sources[key]["page_scopes"]
        }
    assert all(page["status"] == "failed" for page in posted["gem"])

    page = posted["hites"][0]
    allowed = posted["gem"][0]
    with database_engine().begin() as conn:
        conn.execute(text("""UPDATE scan_pages SET status='completed',completed_at=now()
            WHERE scan_id=:id AND source_key='hites' AND page_key=:key"""), {"id": UUID(run["id"]), "key": page["key"]})
        conn.execute(text("""
            INSERT INTO portal_route_revalidations(id,host,scan_id,source_key,page_key,url,original_block_code,
                permission_url,permission_summary,state,checked_at,expires_at,fingerprint)
            VALUES(gen_random_uuid(),'bidplus.gem.gov.in',:id,'gem',:key,:url,'ROBOTS_DENIED',
                :url,'Fixture for an exact authorized listing route.','validated',now(),now()+interval '1 hour',repeat('a',64))
        """), {"id": UUID(run["id"]), "key": allowed["key"], "url": allowed["url"]})

    updated = preview(client, "punjab")
    assert updated["active_scan"]["id"] == run["id"]
    updated_sources = {source["key"]: source for source in updated["sources"]}
    assert updated_sources["hites"]["completed_checkpoints"][0]["page_key"] == page["key"]
    assert updated_sources["gem"]["revalidated_checkpoints"] == [
        {"checkpoint": allowed["key"], "host": "bidplus.gem.gov.in"}
    ]
    assert allowed["key"] not in updated_sources["gem"]["holds"][0]["checkpoints"]
    latest = client.get("/scans/latest").json()["scan"]
    source = next(source for source in latest["sources"] if source["key"] == "gem")
    assert [page["key"] for page in source["pages"] if page["can_retry"]] == [allowed["key"]]
    assert client.post(f"/scans/{run['id']}/actions", json={"action": "cancel"}).is_success
    relaunched = client.post("/scans", json={"mode": "comprehensive", "regions": ["punjab"], "plan_key": plan["plan_key"]})
    assert relaunched.is_success, relaunched.text
    source = next(source for source in relaunched.json()["scan"]["sources"] if source["key"] == "gem")
    assert [page["key"] for page in source["pages"] if page["status"] == "pending"] == [allowed["key"]]


def test_preview_preserves_quick_standard_deep_and_unscoped_comprehensive(test_schema, client):
    setup_catalog()
    for mode in ("quick", "deep", "comprehensive"):
        plan = preview(client, mode=mode)
        assert plan["mode"] == mode
        queries = next(source["queries"] for source in plan["sources"] if source["key"] == "gem")
        if mode == "quick":
            assert len(queries) == 5 and {query["form"] for query in queries} == {"keyword"}
        elif mode == "deep":
            assert len(queries) > 5 and {query["form"] for query in queries} == {"keyword"}
        else:
            assert {query["form"] for query in queries} == {"category", "ministry", "consignee", "buyer-state", "boq"}
    for filter_ in ("mode=quick&regions=punjab", "mode=deep&regions=punjab", "mode=comprehensive&regions=unknown"):
        assert client.get(f"/scans/plan?{filter_}").status_code == 422
