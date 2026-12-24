"""Observe a bounded set of reviewed listing pages through the normal scan queue."""

from dataclasses import dataclass
from datetime import timedelta

from fastapi import APIRouter, HTTPException, Request
import psycopg
from psycopg.rows import dict_row
from sqlalchemy.exc import SQLAlchemyError

from critical_app.adapters.aiims_jammu import DIRECT_JAMMU_AUTOMATION_ENABLED
from critical_app.adapters.himalayan_institutions import UNIVERSITY
from critical_app.adapters.hmscl_rate_contracts import contract_page
from critical_app.adapters.regional_notices import GMSH
from critical_app.adapters.types import PageSpec
from critical_app.scan_planning import checkpoint_access
from critical_app.scans import (
    AUTOMATIC_PAGE_TRANSIENT_CODES, LATEST_AUTOMATED_SCAN_SQL, MAX_PAGE_ATTEMPTS, ScanConflict, adapters, event, legacy_hites_gate_sql,
    scan_block_code_sql, scan_request_host_sql, start_scan, transaction,
)
from critical_app.source_capabilities import DIRECT_OPT_IN_SOURCES


router = APIRouter(prefix="/coverage/canaries")
MARKER = "canary_scan"
INTERVAL = timedelta(days=7)
UTTARAKHAND_MIRROR = "https://uktenders.gov.in/nicgep/app?page=FrontEndTendersByOrganisation&service=page"
HARYANA_MIRROR = "https://etenders.hry.nic.in/nicgep/app"
CHANDIGARH_MIRROR = "https://etenders.chd.nic.in/nicgep/app"
GEM_MIRROR = "https://bidplus.gem.gov.in/advance-search"


@dataclass(frozen=True)
class Target:
    name: str
    scope: str
    mirrors: tuple[tuple[str, str], ...]
    page: PageSpec | None = None
    rate_contracts: bool = False


# Exact PageSpecs keep a future change to an adapter's normal plan from expanding
# the canary into an archive, a search workflow or a new unreviewed route.
TARGETS = {
    "gmc-doon": Target(
        "Government Doon Medical College", "Institutional tender register",
        (("Uttarakhand eTenders · Principal, Government Doon Medical College", UTTARAKHAND_MIRROR),),
    ),
    "nhm-uttarakhand": Target(
        "NHM Uttarakhand", "Institutional tender notices",
        (("Uttarakhand eTenders · NHM Uttarakhand", UTTARAKHAND_MIRROR),
         ("GeM · Uttarakhand Health and Family Welfare Society", GEM_MIRROR)),
    ),
    "uttarakhand-health": Target(
        "Directorate of Medical Health and Family Welfare", "Institutional tender notices",
        (("Uttarakhand eTenders · Medical Health directorate", UTTARAKHAND_MIRROR),
         ("GeM · Uttarakhand Health and Family Welfare Society", GEM_MIRROR)),
    ),
    "hnbumu": Target(
        "HNB Uttarakhand Medical Education University", "Visible university tender register",
        (), PageSpec("tenders", 1, UNIVERSITY),
    ),
    "hmscl": Target(
        "Haryana Medical Services Corporation", "First page of approved equipment rate contracts",
        (("Haryana eTenders · Haryana Medical Services Corporation", HARYANA_MIRROR),
         ("HMSCL · Tender notices", "https://hmscl.org.in/Notices.aspx")), contract_page(1), rate_contracts=True,
    ),
    "gmsh-sector16": Target(
        "GMSH Sector 16", "GMSH notices on the first Chandigarh public tenders page",
        (("Chandigarh eTenders · Administration Health", CHANDIGARH_MIRROR),
         ("GeM · Search GMSH Sector 16 buyer and consignee", GEM_MIRROR)), PageSpec("tenders", 1, GMSH),
    ),
    "bbmb-nangal": Target(
        "Bhakra Beas Management Board, Nangal", "Dedicated Nangal hospital tender listing",
        (("GeM · Search the BBMB buyer and confirm the Nangal hospital consignee", GEM_MIRROR),),
    ),
}

EXCLUDED_STATUSES = {
    "user_disabled": "The source is disabled in the local registry.",
    "permission_required": "Publisher permission is required for automated retrieval.",
    "manual_only": "The source is marked for manual review in the local registry.",
    "temporarily_unavailable": "The source is marked unavailable in the local registry.",
    "unavailable": "The source is marked unavailable in the local registry.",
}


def is_canary_scan(conn, scan_id):
    return conn.execute("SELECT EXISTS (SELECT FROM scan_events WHERE scan_id=%s AND kind=%s)",
                        (scan_id, MARKER)).fetchone()[0]


def access_plan(cur, *, lock_sources=False):
    lock = " FOR SHARE" if lock_sources else ""
    catalog = {row["key"]: row for row in cur.execute("""
        SELECT key,status,direct_opt_in,detail FROM sources WHERE key=ANY(%s)
        ORDER BY key
    """ + lock, (list(TARGETS),))}
    registry = adapters()
    pages, excluded = {}, {}
    for key, target in TARGETS.items():
        source = catalog.get(key)
        adapter = registry.get(key)
        if source is None:
            excluded[key] = ("not_probed", "The source is absent from the local registry.")
        elif target.page is None:
            excluded[key] = (
                "not_probed", "No reviewed direct canary is configured for this authority. See the official publication routes.",
            )
        elif source["status"] in EXCLUDED_STATUSES:
            excluded[key] = ("not_probed", source["detail"] or EXCLUDED_STATUSES[source["status"]])
        elif key in DIRECT_OPT_IN_SOURCES and not source["direct_opt_in"]:
            excluded[key] = ("not_probed", "Direct retrieval requires operator opt-in.")
        elif not adapter or target.page not in adapter.plan():
            excluded[key] = ("not_probed", "There is no reviewed automated starting page for this listing.")
        else:
            pages[key] = target.page
    gates = checkpoint_access(cur, pages.items())
    for key, page in tuple(pages.items()):
        gate = gates.get((key, page.key))
        if not gate:
            excluded[key] = ("unavailable", "The reviewed route could not be checked against the local portal gates.")
        elif code := gate["block_code"]:
            excluded[key] = ("unavailable", f"The normal scanner requires access review for this route ({code}).")
        elif gate["next_allowed"]:
            excluded[key] = ("unavailable", "The route is within a publisher or scanner cooldown.")
        else:
            continue
        del pages[key]
    return pages, excluded


def cadence(cur, *, lock_schedule=False):
    lock = " FOR SHARE" if lock_schedule else ""
    schedule = cur.execute("SELECT frequency FROM local_scan_schedule WHERE id" + lock).fetchone()
    enabled = bool(schedule and schedule["frequency"] in {"weekly", "daily"})
    row = cur.execute("""
        SELECT clock_timestamp() AS now,(SELECT max(at) FROM scan_events WHERE kind=%s) AS last_queued_at
    """, (MARKER,)).fetchone()
    last = row["last_queued_at"]
    return enabled, last + INTERVAL if last else None, row["now"]


def queue_canary(conn, *, automatic=False):
    with conn.cursor(row_factory=dict_row) as cur:
        # The regular scheduler locks local_scan_schedule before the scan creation
        # mutex. Keep the same lock order and let the normal scan take priority.
        if automatic:
            schedule = cur.execute("""
                SELECT frequency,next_due_at,clock_timestamp() AS now FROM local_scan_schedule WHERE id FOR SHARE
            """).fetchone()
            if (not schedule or schedule["frequency"] not in {"daily", "weekly"} or
                    schedule["next_due_at"] and schedule["next_due_at"] <= schedule["now"]):
                return None
        if not cur.execute("SELECT pg_try_advisory_xact_lock(712054302) AS locked").fetchone()["locked"]:
            raise ScanConflict("Another scan control is in progress. Try again shortly.")
        if cur.execute("SELECT FROM scans WHERE status IN ('queued','running','paused')").fetchone() is not None:
            raise ScanConflict("A scan is already active. Open it to continue.")
        # Keep eligible transient retries, including a future Retry-After. An
        # access hold leaves that checkpoint for review and must not stop the
        # canary from checking unrelated routes.
        waiting = cur.execute(f"""
            SELECT EXISTS (
                SELECT FROM scan_pages p JOIN scans s ON s.id=p.scan_id
                JOIN sources src ON src.key=p.source_key
                LEFT JOIN scan_hosts h ON h.host={scan_request_host_sql()}
                {legacy_hites_gate_sql()}
                WHERE p.scan_id=({LATEST_AUTOMATED_SCAN_SQL})
                  AND s.status IN ('partial','failed')
                  AND src.status NOT IN ('user_disabled','manual_only','permission_required')
                  AND (src.key<>ALL(%s) OR src.direct_opt_in)
                  AND (p.source_key<>'aiims-jammu' OR %s)
                  AND p.status='failed' AND p.retryable AND p.retry_at IS NOT NULL
                  AND p.attempts BETWEEN 1 AND %s
                  AND (p.error_code=ANY(%s) OR (p.error_code='HTTP_ERROR'
                    AND (p.http_status IN (408,429) OR p.http_status BETWEEN 500 AND 599)))
                  AND {scan_block_code_sql()} IS NULL
            ) AS waiting
        """, (sorted(DIRECT_OPT_IN_SOURCES), DIRECT_JAMMU_AUTOMATION_ENABLED, MAX_PAGE_ATTEMPTS-1,
              sorted(AUTOMATIC_PAGE_TRANSIENT_CODES))).fetchone()["waiting"]
        if waiting:
            if automatic:
                return None
            raise ScanConflict("The latest scan still has automatic retry work. Allow it to finish first.")
        if automatic:
            enabled, due, now = cadence(cur)
            if not enabled or due and due > now:
                return None
        pages, _ = access_plan(cur, lock_sources=True)
        if not pages:
            raise ScanConflict("No reviewed canary listing is currently eligible. See source status and official mirrors.")
        scan_id = start_scan(conn, page_plan={key: [page] for key, page in pages.items()})
        trigger = "weekly schedule" if automatic else "manual request"
        event(conn, scan_id, MARKER, f"Queued {len(pages)} public listing checkpoints for the canary {trigger}.")
        return {"scan_id": scan_id, "sources": list(pages)}


def canary_history(cur):
    reviewed = [(key, target.page.key, target.page.number, target.page.url)
                for key, target in TARGETS.items() if target.page]
    history = {key: [] for key in TARGETS}
    for row in cur.execute("""
        SELECT plan.source_key,p.*
        FROM unnest(%s::text[],%s::text[],%s::integer[],%s::text[]) AS plan(source_key,page_key,page_number,url)
        CROSS JOIN LATERAL (
            SELECT p.scan_id,p.status,p.attempts,p.error_code,p.detail,p.completed_at,p.last_attempt,
                p.observation_count,p.drift->'added' AS added
            FROM scan_pages p JOIN scans s ON s.id=p.scan_id
            WHERE p.source_key=plan.source_key AND p.page_key=plan.page_key
              AND p.page_number=plan.page_number AND p.url=plan.url
              AND EXISTS (SELECT FROM scan_events e WHERE e.scan_id=p.scan_id AND e.kind=%s)
            ORDER BY s.started_at DESC,s.id DESC LIMIT 8
        ) p
    """, (*map(list, zip(*reviewed)), MARKER)):
        history[row["source_key"]].append(row)
    return history


def observation_state(row, target):
    if row["status"] == "completed":
        count = row["observation_count"]
        noun = "rate contract records" if target.rate_contracts else "notices"
        return ("reachable" if count else "checked_empty", f"The scanner observed {count} {noun} in this listing scope.")
    if row["status"] in {"pending", "running", "paused"}:
        return "queued", f"The listing checkpoint is {row['status']} in Scan Monitor."
    if row["status"] == "failed" and row["attempts"]:
        return "failed", row["detail"] or "The listing check failed."
    return "not_probed", row["detail"] or "The saved checkpoint ended before a listing result was collected."


def outcome_alerts(key, target, rows):
    alerts = []
    first = rows[0] if rows else None
    if not first or first["status"] != "completed":
        return False, alerts
    previous = next((row for row in rows[1:]
                     if row["status"] == "completed" or row["status"] == "failed" and row["attempts"]), None)
    recovered = bool(previous and previous["status"] == "failed" and previous["error_code"] not in {
        "ADAPTER_ERROR", "DATABASE_ERROR", "SOURCE_DISABLED", "UNSUPPORTED_PAGE", "UNSUPPORTED_SOURCE",
    })
    common = {"key": key, "at": first["completed_at"], "scan_id": first["scan_id"]}
    if recovered:
        alerts.append({**common, "kind": "recovered",
                       "message": f"{target.name} returned a readable listing after its earlier canary failed."})
    count = len({row["key"] for row in first["added"] or ()})
    if count and not target.rate_contracts:
        alerts.append({**common, "kind": "new_notices", "count": count,
                       "message": f"{target.name} showed {count} additional notice(s) compared with the prior successful read of this listing."})
    return recovered, alerts


def read_canaries(conn):
    with conn.cursor(row_factory=dict_row) as cur:
        _, excluded = access_plan(cur)
        history = canary_history(cur)
        enabled, due, _ = cadence(cur)
    sources, alerts = [], []
    for key, target in TARGETS.items():
        rows = history[key]
        latest = rows[0] if rows else None
        recovered, source_alerts = outcome_alerts(key, target, rows)
        alerts.extend(source_alerts)
        state, detail = excluded.get(key) or (
            observation_state(latest, target) if latest else ("eligible", "No canary checkpoint has run yet.")
        )
        last_checked = next((row["completed_at"] or row["last_attempt"] for row in rows
                             if row["status"] == "completed" or row["status"] == "failed" and row["attempts"]), None)
        sources.append({"key": key, "name": target.name, "state": state, "detail": detail, "scope": target.scope,
                        "url": target.page.url if target.page else None, "last_checked_at": last_checked,
                        "scan_id": latest["scan_id"] if latest else None, "recovered": recovered,
                        "mirrors": [{"label": label, "url": url} for label, url in target.mirrors]})
    return {"sources": sources, "alerts": alerts, "automatic_enabled": enabled, "next_due_at": due if enabled else None}


def bound_transaction(conn):
    conn.execute("SET LOCAL lock_timeout = '750ms'")
    conn.execute("SET LOCAL statement_timeout = '3s'")


def canary_tick():
    """Queue an eligible weekly run only while the operator schedule is enabled."""
    try:
        with transaction() as conn:
            bound_transaction(conn)
            return queue_canary(conn, automatic=True)
    except (ScanConflict, psycopg.errors.LockNotAvailable):
        return None


@router.get("")
def canary_report():
    try:
        with transaction(snapshot=True) as conn:
            bound_transaction(conn)
            return read_canaries(conn)
    except (ValueError, psycopg.Error, SQLAlchemyError):
        raise HTTPException(503, "Canary status storage is unavailable. Check database readiness.") from None


@router.post("/check", status_code=202)
def check_canaries(request: Request):
    if request.headers.get("content-type", "").partition(";")[0].strip().lower() != "application/json":
        raise HTTPException(415, "Canary checks require a JSON request.")
    try:
        with transaction() as conn:
            bound_transaction(conn)
            return queue_canary(conn)
    except ScanConflict as exc:
        raise HTTPException(409, str(exc)) from None
    except psycopg.errors.LockNotAvailable:
        raise HTTPException(409, "Another local operation is in progress. Try again shortly.") from None
    except (ValueError, psycopg.Error, SQLAlchemyError):
        raise HTTPException(503, "Canary scans cannot be queued. Check database readiness.") from None
