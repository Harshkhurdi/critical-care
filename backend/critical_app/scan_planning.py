"""Read-only scan previews for the same listing plans used by the queue."""

from collections import defaultdict
from hashlib import sha256
import json
from typing import Annotated, Literal

from fastapi import APIRouter, HTTPException, Query
import psycopg
from psycopg.rows import dict_row
from sqlalchemy.exc import SQLAlchemyError

from critical_app.adapters import gem, hites
from critical_app.adapters.nic_organisations import ORGANISATIONS
from critical_app.adapters.punjab_haryana_buyers import EXACT_BUYER_BRANCHES
from critical_app.portal_route_policy import operation_hold_key_sql
from critical_app.scans import (
    adapters, legacy_hites_gate_sql, mode_plans, regional_scan_plan, scan_block_code_sql, scan_request_host, transaction,
)


router = APIRouter()
ScanMode = Literal["quick", "deep", "comprehensive", "verify"]
Region = Literal["punjab", "chandigarh", "himachal-pradesh", "jammu-and-kashmir", "haryana", "uttarakhand"]


def scan_plan_key(mode, regions, plans):
    work = [(source, [(page.key, page.number, page.url) for page in plans[source]]) for source in sorted(plans)]
    return sha256(json.dumps((mode, sorted(set(regions)), work)).encode()).hexdigest()


def gem_queries(pages):
    queries = {}
    for page in pages:
        if position := gem.GeMAdapter.regional_position(page):
            query, _, begin, end, ordinal = position
            item = queries.setdefault(query.key, {**query.preview(), "windows": []})
            item["windows"].append({
                "from": begin, "through": end, "checkpoint": page.key,
                "fields": gem.advanced_payload(query, begin.isoformat(), end.isoformat(), ordinal),
            })
        else:
            deep = gem.GeMAdapter.deep_position(page)
            key = deep[0] if deep else page.key
            if key in gem.DEEP_SEARCH_TERMS:
                queries[key] = {
                    "key": key, "form": "keyword", "applicable_regions": (), "institution": None,
                    "parent_organization": None, "buyer_scope": None, "buyer_state": None, "consignee_scope": None,
                    "equipment_scope": gem.DEEP_SEARCH_TERMS[key], "publication_route": page.url,
                    "search_limitations": (
                        f"Nationwide ongoing bid keyword search, capped at {deep[2]} pages."
                        if deep and deep[2] else "Nationwide ongoing bid keyword search, first page only."
                    ),
                    "exact_value": gem.DEEP_SEARCH_TERMS[key], "windows": [],
                }
    return list(queries.values())


def source_page_scopes(source, pages):
    groups = []
    organisations = dict(ORGANISATIONS.get(source, ()))
    for page in pages:
        entry = {"key": page.key, "title": page.key, "url": page.url, "buyers": []}
        if source == "hites" and page in hites.ARCHIVE_PAGES:
            entry["title"] = f"HITES archive title or reference contains {hites.ARCHIVE_PAGES[page]}"
        organisation_key = page.key.removeprefix("organisation:")
        if page.key.startswith("organisation:") and organisation_key in organisations:
            parent = organisations[organisation_key]
            entry["title"] = parent
            entry["buyers"] = [
                " → ".join((parent, *branches)) for branches in EXACT_BUYER_BRANCHES.get((source, parent), {})
            ]
        groups.append(entry)
    return groups


def previous_checkpoints(cur, scoped_pages):
    if not scoped_pages:
        return {}
    sources, keys, numbers, urls = zip(*[
        (source, page.key, page.number, page.url) for source, page in scoped_pages
    ])
    rows = cur.execute("""
        SELECT DISTINCT ON (p.source_key,p.page_key) p.source_key,p.page_key,p.page_number,
            p.completed_at,p.scan_id
        FROM unnest(%s::text[],%s::text[],%s::integer[],%s::text[]) AS plan(source_key,page_key,page_number,url)
        JOIN scan_pages p USING(source_key,page_key,page_number,url)
        WHERE p.status='completed'
        ORDER BY p.source_key,p.page_key,p.completed_at DESC,p.scan_id
    """, (list(sources), list(keys), list(numbers), list(urls))).fetchall()
    completed = defaultdict(list)
    for row in rows:
        completed[row["source_key"]].append(row)
    return completed


def checkpoint_access(cur, scoped_pages):
    candidates = [(source, page.key, page.url, host) for source, page in scoped_pages
                  if (host := scan_request_host(source, page))]
    if not candidates:
        return {}
    rows = cur.execute(f"""
        SELECT p.source_key,p.page_key,p.host,coalesce(h.block_code,legacy.block_code) AS host_code,
            {scan_block_code_sql()} AS block_code,
            CASE WHEN timing.next_allowed>clock_timestamp() THEN timing.next_allowed END AS next_allowed
        FROM unnest(%s::text[],%s::text[],%s::text[],%s::text[])
            AS p(source_key,page_key,url,host)
        LEFT JOIN scan_hosts h ON h.host=p.host
        {legacy_hites_gate_sql()}
        CROSS JOIN LATERAL (
            SELECT greatest(h.next_allowed,legacy.next_allowed,max(r.cooldown_until)) AS next_allowed
            FROM portal_listing_holds r WHERE r.host IN (h.host,legacy.host) AND r.source_key=p.source_key
                AND {operation_hold_key_sql('r', 'p.page_key')}
                AND r.url=p.url AND r.method=scan_listing_method(p.source_key,p.page_key)
                AND r.cleared_at IS NULL
        ) timing
    """, tuple(map(list, zip(*candidates))))
    return {(row["source_key"], row["page_key"]): row for row in rows}


def exclusions(catalog, base, plans, regions):
    rows = []
    for source in catalog.values():
        key = source["key"]
        if key in plans:
            continue
        if key in base:
            reason = "The route has no reviewed scope for the selected regions."
        elif source["status"] == "user_disabled":
            reason = source["detail"] or "Disabled in the local source registry."
        elif key not in adapters():
            reason = source["detail"] or "The registry has no automated retrieval for this route."
        else:
            reason = "There are no supported starting checkpoints for the selected mode."
        rows.append({"key": key, "name": source["name"], "reason": reason})
    if regions:
        selected_queries = {item["key"] for item in gem_queries(plans.get("gem", ()))}
        for query in gem_queries(base.get("gem", ())):
            if query["key"] not in selected_queries:
                reason = ("This nationwide query has no reviewed buyer or consignee scope for a regional plan."
                          if not query["applicable_regions"] else "The query applies to other reviewed regions.")
                rows.append({"key": f"gem:{query['key']}", "name": f"GeM · {query['exact_value']}", "reason": reason})
    return rows


def describe_scan_plan(conn, mode, regions):
    base = mode_plans(conn, mode)
    plans = regional_scan_plan(conn, regions, plans=base) if regions else base
    scoped_pages = [(source, page) for source, pages in plans.items() for page in pages]
    with conn.cursor(row_factory=dict_row) as cur:
        catalog = {row["key"]: row for row in cur.execute(
            "SELECT key,name,region,status,detail FROM sources ORDER BY name,key"
        )}
        access = checkpoint_access(cur, scoped_pages)
        completed = previous_checkpoints(cur, scoped_pages)
        active = cur.execute("""
            SELECT id,mode,status FROM scans WHERE status IN ('queued','running','paused')
            ORDER BY started_at DESC,id DESC LIMIT 1
        """).fetchone()

    registry = adapters()
    included = []
    for source, pages in plans.items():
        held_pages = defaultdict(list)
        clearances = []
        for page in pages:
            gate = access.get((source, page.key))
            if not gate:
                continue
            code, host, next_allowed = gate["block_code"], gate["host"], gate["next_allowed"]
            if gate["host_code"] and not code:
                clearances.append({"checkpoint": page.key, "host": host})
            if code or next_allowed:
                held_pages[(host, code, next_allowed)].append(page.key)
        included.append({
            "key": source,
            "name": catalog[source]["name"],
            "region": catalog[source]["region"],
            "scope": getattr(registry[source], "scope", None),
            "starting_pages": len(pages),
            "page_scopes": source_page_scopes(source, pages),
            "queries": gem_queries(pages) if source == "gem" else [],
            "holds": [{"host": host, "block_code": code, "next_allowed": next_allowed, "checkpoints": checkpoints}
                      for (host, code, next_allowed), checkpoints in held_pages.items()],
            "revalidated_checkpoints": clearances,
            "completed_checkpoints": completed.get(source, []),
        })
    return {
        "mode": mode,
        "regions": list(dict.fromkeys(regions)),
        "plan_key": scan_plan_key(mode, regions, plans),
        "starting_pages": len(scoped_pages),
        "estimate_note": "The count covers starting checkpoints. Supported portals may publish additional pages during retrieval.",
        "sources": included,
        "excluded": exclusions(catalog, base, plans, regions),
        "active_scan": active,
    }


@router.get("/scans/plan")
def scan_plan(mode: ScanMode, regions: Annotated[list[Region] | None, Query(min_length=1, max_length=6)] = None):
    if regions and mode != "comprehensive":
        raise HTTPException(422, "Select Comprehensive Deep for a regional scan.")
    try:
        with transaction(snapshot=True) as conn:
            return describe_scan_plan(conn, mode, regions or ())
    except (ValueError, psycopg.Error, SQLAlchemyError):
        raise HTTPException(503, "Scan storage unavailable. Check the database and migration status in /health.") from None
