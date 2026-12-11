"""Compare scoped discovery with document-verified delivery for every equipment family."""

from collections import defaultdict

from fastapi import APIRouter
from sqlalchemy import text

from critical_app.adapters import ADAPTERS, PageSpec, gem, hites
from critical_app.database import database_engine
from critical_app.scans import HITES_REGION_TERMS, REGIONAL_GEM_STATES, listing_position
from critical_app.source_requirements import read_source_requirements

router = APIRouter()

GEM_REGIONS = {value: key for key, value in REGIONAL_GEM_STATES.items()}


def hites_page_scope(page):
    spec = PageSpec(page["page_key"], page["page_number"], page["url"])
    position = hites.listing_position(spec) or hites.document_position(spec)
    return position[0].key if position else None


def scoped_page_region(page, sources, regional_queries):
    if page["source_key"] == "hites":
        scope = hites_page_scope(page)
        term = scope.removeprefix("archive:") if scope else None
        return next((key for key, terms in HITES_REGION_TERMS.items() if term in terms), None)
    if page["source_key"] != "gem":
        return sources[page["source_key"]]["region"]
    parts = page["page_key"].split(":")
    if len(parts) < 2 or not parts[1].startswith("regional-"):
        return None
    query = regional_queries.get(parts[1].removeprefix("regional-"))
    return GEM_REGIONS.get(query.parent) if query and query.form in {"buyer-state", "consignee"} else None


def read_matrix(conn):
    sources = {row["key"]: dict(row) for row in conn.execute(text("""
        SELECT key,name,region,status,detail FROM sources ORDER BY name
    """)).mappings()}
    regional_queries = {query.key: query for query in gem.REGIONAL_QUERIES}
    active_region_keys = {GEM_REGIONS[q.parent] for q in regional_queries.values()
                          if q.form in {"buyer-state", "consignee"} and q.parent in GEM_REGIONS}
    selected = conn.execute(text("""
        SELECT id,mode,status,started_at,finished_at,reconciles_scan_id FROM scans
        ORDER BY (mode='comprehensive') DESC,started_at DESC,id DESC LIMIT 1
    """)).mappings().first()
    pages = conn.execute(text("""
        SELECT DISTINCT ON (source_key,page_key) source_key,page_key,page_number,url,status,tender_ids,error_code,scope_limit
        FROM scan_pages WHERE scan_id IN (:id,:previous)
        ORDER BY source_key,page_key,(scan_id=:id) DESC
    """), {"id": selected["id"], "previous": selected["reconciles_scan_id"]}).mappings().all() if selected else []
    by_region = defaultdict(list)
    for page in pages:
        region = scoped_page_region(page, sources, regional_queries)
        if region:
            by_region[region].append(page)
    tender_evidence = conn.execute(text("""
        SELECT t.id::text AS id, i.category_key,
               bool_or(i.classification='confirmed') AS confirmed,a.id IS NOT NULL AS active,t.verification_at,
               ARRAY(SELECT region_key FROM current_tender_regions tr WHERE tr.tender_id=t.id) AS regions,
               ARRAY(SELECT region_key FROM verified_equipment_destinations d
                     WHERE d.tender_id=t.id AND d.category_key=i.category_key) AS equipment_regions
        FROM tenders t JOIN tender_items i ON i.tender_id=t.id
        LEFT JOIN active_tenders a ON a.id=t.id
        WHERE t.review_state<>'excluded' AND i.classification IN ('confirmed','review') AND i.category_key IS NOT NULL
        GROUP BY t.id,i.category_key,a.id
    """)).mappings().all()
    by_category = defaultdict(list)
    for row in tender_evidence:
        by_category[row["category_key"]].append(row)

    regions = conn.execute(text("SELECT key,label FROM regions ORDER BY sort_order")).mappings().all()
    categories = conn.execute(text("SELECT key,label FROM categories ORDER BY sort_order")).mappings().all()
    rows = []
    for region in regions:
        key = region["key"]
        regional = by_region[key]
        configured = [s for s in sources.values() if s["region"] == key
                      or s["key"] == "gem" and key in active_region_keys
                      or s["key"] == "hites" and key in HITES_REGION_TERMS]
        checked = {p["source_key"] for p in regional if p["status"] == "completed"}
        queries = defaultdict(list)
        for page in regional:
            if page["source_key"] == "hites":
                group = ("hites", hites_page_scope(page))
            else:
                group, _ = listing_position(page["source_key"], page["page_key"], page["url"])
            queries[(page["source_key"],group)].append(page)
        observed_ids = {str(tid) for page in regional if page["status"] == "completed"
                        for tid in (page["tender_ids"] or ())}
        done = sum(page["status"] == "completed" for page in regional)
        for category in categories:
            candidates = [r for r in by_category[category["key"]] if r["id"] in observed_ids or key in r["regions"]]
            confirmed = sum(r["confirmed"] for r in candidates)
            verified = [r for r in candidates if key in r["equipment_regions"]]
            active = sum(r["active"] for r in verified)
            last_check = max((row["verification_at"] for row in verified if row["verification_at"]), default=None)
            if active:
                result = "Verified active opportunities found."
            elif verified:
                result = "Verified deliveries lack a current, conflict-free open status and exact future deadline."
            elif confirmed:
                result = "Confirmed equipment lacks matching verified delivery to this region."
            elif candidates:
                result = "Candidates still need qualifying equipment evidence."
            elif done:
                result = "No candidates in the checked scope."
            else:
                result = "The selected scan has no completed discovery pages for this region."
            rows.append({
                "region": region["label"], "region_key": key, "equipment": category["label"],
                "equipment_key": category["key"], "configured_sources": [s["name"] for s in configured],
                "implemented_sources": [s["name"] for s in configured if s["key"] in ADAPTERS],
                "checked_sources": [s["name"] for s in configured if s["key"] in checked],
                "executed_regional_queries": sum(any(p["status"] == "completed" for p in group) for group in queries.values()),
                "outstanding_regional_queries": sum(any(p["status"] != "completed" for p in group) for group in queries.values()),
                "regional_pages_processed": done, "regional_pages_remaining": len(regional)-done,
                "candidates": len(candidates), "confirmed_equipment": confirmed,
                "verified_delivery": len(verified), "verified_active": active,
                "result": result, "last_verified_status": last_check,
                "access_limits": sorted({s["detail"] for s in configured if s["status"] in {"manual_only","unsupported"} and s["detail"]}
                                        | {p["scope_limit"] for p in regional if p["scope_limit"]}
                                        | {p["error_code"] for p in regional if p["status"] != "completed" and p["error_code"]}),
            })
    return {"scope_scan": dict(selected) if selected else None, "rows": rows,
            "basis": "The selected run may cover specific regions. Its recovery checks include earlier committed checkpoints from the linked run. Verified delivery uses saved official evidence."}


@router.get("/coverage/matrix")
def coverage_matrix():
    with database_engine().begin() as conn:
        conn.exec_driver_sql("SET TRANSACTION ISOLATION LEVEL REPEATABLE READ, READ ONLY")
        return read_matrix(conn)


@router.get("/coverage/sources")
def source_coverage_matrix():
    with database_engine().begin() as conn:
        conn.exec_driver_sql("SET TRANSACTION ISOLATION LEVEL REPEATABLE READ, READ ONLY")
        return read_source_requirements(conn)
