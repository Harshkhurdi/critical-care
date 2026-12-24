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
        conn.exec_driver_sql("""
            INSERT INTO scan_hosts(host,block_code) VALUES
              ('bidplus.gem.gov.in','ROBOTS_DISALLOWED'),('eproc.punjab.gov.in','ACCESS_DENIED')
        """)
    plan = preview(client, "punjab")
    sources = {source["key"]: source for source in plan["sources"]}
    gem = sources["gem"]
    held = gem["holds"][0]
    assert (held["host"], held["block_code"], len(held["checkpoints"])) == (
        "bidplus.gem.gov.in", "ROBOTS_DISALLOWED", gem["starting_pages"],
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
    assert all(p["status"] == "failed" and p["error_code"] == "ROBOTS_DISALLOWED" for p in posted["gem"])
    assert all(p["status"] == "failed" and p["error_code"] == "ACCESS_DENIED" for p in posted["punjab-eproc"])

    page = posted["hites"][0]
    allowed = next(p for p in posted["punjab-eproc"] if p["key"] == "latest-home")
    with database_engine().begin() as conn:
        conn.execute(text("""UPDATE scan_pages SET status='completed',completed_at=now()
            WHERE scan_id=:id AND source_key='hites' AND page_key=:key"""), {"id": UUID(run["id"]), "key": page["key"]})
        # Only the reviewed NIC listing can be cleared. Even a matching saved review
        # cannot override a host-wide robots policy.
        conn.execute(text("""
            INSERT INTO portal_route_revalidations(id,host,scan_id,source_key,page_key,url,original_block_code,
                permission_url,permission_summary,state,checked_at,expires_at,fingerprint)
            SELECT gen_random_uuid(),host,scan_id,source_key,page_key,url,error_code,
                url,'Fixture for an exact listing review.','validated',now(),now()+interval '1 hour',repeat('a',64)
            FROM scan_pages WHERE scan_id=:id AND (
                (source_key='punjab-eproc' AND page_key=:allowed) OR (source_key='gem' AND page_key=:blocked)
            )
        """), {"id": UUID(run["id"]), "allowed": allowed["key"], "blocked": posted["gem"][0]["key"]})

    updated = preview(client, "punjab")
    assert updated["active_scan"]["id"] == run["id"]
    updated_sources = {source["key"]: source for source in updated["sources"]}
    assert updated_sources["hites"]["completed_checkpoints"][0]["page_key"] == page["key"]
    assert updated_sources["gem"]["revalidated_checkpoints"] == []
    assert updated_sources["gem"]["holds"] == gem["holds"]
    assert updated_sources["punjab-eproc"]["revalidated_checkpoints"] == [
        {"checkpoint": allowed["key"], "host": "eproc.punjab.gov.in"}
    ]
    assert set(updated_sources["punjab-eproc"]["holds"][0]["checkpoints"]) == {
        p["key"] for p in posted["punjab-eproc"] if p["key"] != allowed["key"]
    }
    latest = client.get("/scans/latest").json()["scan"]
    assert [(s["key"], p["key"]) for s in latest["sources"] for p in s["pages"] if p["can_retry"]] == [
        ("punjab-eproc", allowed["key"])
    ]
    assert client.post(f"/scans/{run['id']}/actions", json={"action": "cancel"}).is_success
    relaunched = client.post("/scans", json={"mode": "comprehensive", "regions": ["punjab"], "plan_key": plan["plan_key"]})
    assert relaunched.is_success, relaunched.text
    restarted = {s["key"]: s["pages"] for s in relaunched.json()["scan"]["sources"]}
    assert all(p["status"] == "failed" and p["error_code"] == "ROBOTS_DISALLOWED" for p in restarted["gem"])
    assert [p["key"] for p in restarted["punjab-eproc"] if p["status"] == "pending"] == [allowed["key"]]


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
