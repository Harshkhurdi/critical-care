"""Diagnose publisher access holds and check one saved, reviewed public listing."""

from dataclasses import dataclass
from datetime import datetime, timedelta
import logging
import re
from types import SimpleNamespace
from typing import Literal
from urllib.parse import urlsplit
from uuid import UUID, uuid4

from fastapi import APIRouter, HTTPException
from psycopg.rows import dict_row
from psycopg.types.json import Jsonb
from pydantic import BaseModel, Field

from critical_app.adapters import ADAPTERS, FetchError, PageSpec
from critical_app.adapters import browser_session
from critical_app.adapters.nic_portal import NICTenderAdapter
from critical_app.adapters.public_http import check_robots, single_listing_probe
from critical_app.database import host_slot_available
from critical_app.portal_route_policy import ACCESS_BLOCKS, ROUTE_HOLDS, is_route_hold, route_access_sql, route_block_code_sql
from critical_app.scans import ASSISTED_SCAN_COMPLETION, ASSISTED_SCAN_MARKER, event, save_listing_comparison, transaction

router = APIRouter(prefix="/portal-holds")
log = logging.getLogger(__name__)
RESTRICTED_SOURCES = {"user_disabled", "permission_required", "manual_only"}


class RouteTarget(BaseModel, extra="forbid"):
    scan_id: UUID
    source_key: str = Field(pattern=r"^[a-z0-9][a-z0-9-]{0,79}$")
    page_key: str = Field(min_length=1, max_length=256, pattern=r"^[^\x00-\x1f\x7f]+$")


class RevalidationRequest(RouteTarget):
    permission_url: str = Field(max_length=900)
    permission_summary: str = Field(min_length=20, max_length=750)
    publisher_permission_confirmed: Literal[True]


def trusted_permission_link(value, host):
    """The reference is recorded for the operator. The app never requests it."""
    try:
        url = urlsplit(value)
        return (url.scheme == "https" and url.hostname == host and url.username is None
                and url.password is None and url.port in (None, 443)
                and value.isprintable() and not any(char in value for char in "\\<>"))
    except ValueError:
        return False


def current_adapter(row, *, assisted=False):
    source = row["source_key"]
    adapter = ADAPTERS.get(source)
    page = PageSpec(row["page_key"], row["page_number"], row["url"])
    if (row["source_status"] in RESTRICTED_SOURCES or row.get("method", "GET") != "GET"
            or not isinstance(adapter, NICTenderAdapter)
            or not adapter.accepts_page(page) or urlsplit(page.url).hostname != row["host"]):
        return None, None
    supports = adapter.supports_assisted_listing if assisted else adapter.supports_listing_check
    if not supports(page):
        return None, None
    return adapter, page


# Scope the explicit human-initiated check budget separately from the automatic
# cooldown. Old scans or repeated retries of one route cannot reset this limit.
PROBE_HISTORY = """
    LEFT JOIN LATERAL (
        SELECT max(e.at) AS last_attempted
        FROM scan_events e JOIN scan_pages checkpoint ON checkpoint.scan_id=e.scan_id
          AND checkpoint.source_key=e.source_key AND checkpoint.page_number=e.page_number
        WHERE checkpoint.host=r.host AND checkpoint.source_key=r.source_key
          AND checkpoint.page_key=r.page_key AND checkpoint.url=r.url
          AND e.kind IN ('portal_probe_started','assisted_session_started')
    ) probe ON true
"""


def listing_holds(cur):
    rows = cur.execute(f"""
        SELECT r.host,r.source_key,r.page_key,r.url,r.method,r.block_code,r.block_code AS error_code,
            r.first_seen_at AS first_recorded_failure,r.last_seen_at,greatest(r.cooldown_until,h.next_allowed) AS next_allowed,
            h.lease_until,h.block_code AS host_policy,probe.last_attempted,
            greatest(h.next_allowed,h.lease_until,probe.last_attempted+interval '10 minutes') AS probe_after,
            p.page_number,p.scan_id,p.status,p.detail,p.last_attempt,catalog.status AS source_status,
            a.id AS assistance_id,a.status AS assistance_status,
            (SELECT max(success.completed_at) FROM scan_pages success
                WHERE success.host=r.host AND success.source_key=r.source_key
                  AND success.page_key=r.page_key AND success.url=r.url) AS last_success
        FROM portal_listing_holds r JOIN scan_hosts h ON h.host=r.host
        LEFT JOIN sources catalog ON catalog.key=r.source_key
        LEFT JOIN LATERAL (
            SELECT page_number,scan_id,status,detail,last_attempt
            FROM scan_pages checkpoint
            WHERE checkpoint.host=r.host AND checkpoint.source_key=r.source_key AND checkpoint.page_key=r.page_key
              AND checkpoint.url=r.url AND scan_listing_method(r.source_key,r.page_key)=r.method
            ORDER BY (attempts>0 AND error_code=r.block_code) DESC NULLS LAST,
                     last_attempt DESC NULLS LAST,scan_id DESC LIMIT 1
        ) p ON true
        LEFT JOIN scan_assistance a ON a.scan_id=p.scan_id AND a.source_key=r.source_key AND a.page_key=r.page_key
        {PROBE_HISTORY}
        WHERE r.cleared_at IS NULL AND r.cooldown_until>clock_timestamp()
        ORDER BY r.host,r.source_key,r.page_key,r.method,r.url
    """).fetchall()
    for row in rows:
        supported = (row["scan_id"] is not None and row["host_policy"] is None
                     and current_adapter(row)[0] is not None)
        assisted = (row["scan_id"] is not None and row["host_policy"] is None
                    and row["block_code"] == "CAPTCHA_REQUIRED" and current_adapter(row, assisted=True)[0] is not None)
        row.update(restriction_scope="route", allowed=False, last_revalidated=None, supports_revalidation=supported,
                   supports_assisted_session=assisted)
        row["required_action"] = (
            "Wait for the cooldown or check this saved public listing once. Other routes have independent access."
            if supported or assisted else "Use the official manual workflow or wait for an eligible future check."
        )
        row["routes"] = [row.copy()] if row["scan_id"] else []
    return rows


def nic_checkpoints():
    """Current entry points only. Never expose session URLs or replay historical date windows."""
    return [
        {"host": urlsplit(page.url).hostname, "source_key": source, "page_key": page.key, "url": page.url}
        for source, adapter in ADAPTERS.items() if isinstance(adapter, NICTenderAdapter)
        for page in adapter.plan() + adapter.plan_comprehensive()
    ]


def nic_route_status(cur):
    # Use the same live gate as the worker. A saved assisted observation and
    # an expired cooldown are neither proof of successful automated retrieval.
    return cur.execute(f"""
        SELECT p.host,p.source_key,p.page_key,scan_listing_method(p.source_key,p.page_key) AS method,
            CASE WHEN catalog.key IS NULL THEN 'unregistered'
                 WHEN catalog.status IN ('user_disabled','permission_required','manual_only') THEN catalog.status
                 ELSE {route_block_code_sql()} END AS hold_reason,
            h.next_allowed,history.assisted_at,history.cleared_at
        FROM jsonb_to_recordset(%s::jsonb) p(host text,source_key text,page_key text,url text)
        LEFT JOIN sources catalog ON catalog.key=p.source_key
        LEFT JOIN scan_hosts h ON h.host=p.host
        LEFT JOIN LATERAL (
            SELECT max(e.at) FILTER (WHERE e.kind='assisted_listing_saved') AS assisted_at,
                   max(e.at) FILTER (WHERE e.kind='portal_probe_validated') AS cleared_at
            FROM scan_pages checkpoint JOIN scan_events e
              ON e.scan_id=checkpoint.scan_id AND e.source_key=checkpoint.source_key
              AND e.page_number=checkpoint.page_number
            WHERE checkpoint.host=p.host AND checkpoint.source_key=p.source_key
              AND checkpoint.page_key=p.page_key AND checkpoint.url=p.url
              AND e.kind IN ('assisted_listing_saved','portal_probe_validated')
        ) history ON true
        ORDER BY p.host,p.source_key,p.page_key
    """, (Jsonb(nic_checkpoints()),)).fetchall()


@router.get("")
def portal_holds():
    with transaction(snapshot=True) as conn, conn.cursor(row_factory=dict_row) as cur:
        hosts = cur.execute("""
            SELECT h.host,h.block_code,h.next_allowed,h.lease_until,
                (SELECT max(completed_at) FROM scan_pages p WHERE p.host=h.host) AS last_success,
                (SELECT min(coalesce(p.last_attempt,s.started_at)) FROM scan_pages p JOIN scans s ON s.id=p.scan_id
                    WHERE p.host=h.host AND p.error_code=h.block_code) AS first_recorded_failure,
                (SELECT max(r.checked_at) FROM portal_route_revalidations r WHERE r.host=h.host) AS last_revalidated,
                (SELECT max(r.started_at) FROM portal_route_revalidations r WHERE r.host=h.host) AS last_attempted
            FROM scan_hosts h WHERE h.block_code IS NOT NULL ORDER BY h.host
        """).fetchall()
        routes = cur.execute(f"""
            SELECT DISTINCT ON (p.host,p.source_key,p.page_key,p.url)
                p.host,p.source_key,p.page_key,p.page_number,p.scan_id,p.url,p.status,p.detail,
                p.error_code,p.last_attempt,catalog.status AS source_status,{route_access_sql()} AS allowed,
                scan_listing_method(p.source_key,p.page_key) AS method,
                a.id AS assistance_id,a.status AS assistance_status,
                review.state AS last_review_state,review.checked_at AS last_checked,
                review.expires_at AS authorization_expires,review.detail AS review_detail
            FROM scan_pages p JOIN scan_hosts h USING (host) JOIN scans s ON s.id=p.scan_id
            JOIN sources catalog ON catalog.key=p.source_key
            LEFT JOIN scan_assistance a USING (scan_id,source_key,page_key)
            LEFT JOIN LATERAL (
                SELECT state,checked_at,expires_at,detail FROM portal_route_revalidations r
                WHERE r.host=p.host AND r.source_key=p.source_key AND r.page_key=p.page_key AND r.url=p.url
                ORDER BY r.started_at DESC,r.id DESC LIMIT 1
            ) review ON true
            WHERE h.block_code IS NOT NULL
            ORDER BY p.host,p.source_key,p.page_key,p.url,s.started_at DESC
        """).fetchall()
        scoped = listing_holds(cur)
        nic_routes = nic_route_status(cur)
    for host in hosts:
        host["routes"] = []
        host["restriction_scope"] = "host"
        host["required_action"] = "Use the official manual workflow and respect publisher restrictions."
        for route in routes:
            if route["host"] != host["host"]:
                continue
            route["supports_revalidation"] = host["block_code"] in ROUTE_HOLDS and current_adapter(route)[0] is not None
            route["supports_assisted_session"] = False
            route["next_allowed"] = host["next_allowed"]
            host["routes"].append(route)
        if any(route["supports_revalidation"] for route in host["routes"]):
            host["required_action"] = "Revalidate an exact public route only after documenting publisher authorization."
    return {"holds": hosts + scoped, "nic_routes": nic_routes}


def reserve_revalidation(host, review):
    review_url = review.permission_url.strip()
    rationale = review.permission_summary.strip()
    if not trusted_permission_link(review_url, host) or len(rationale) < 20:
        raise HTTPException(422, "Record a public HTTPS publisher authorization reference and explain the approved scope.")
    token = uuid4()
    with transaction() as conn, conn.cursor(row_factory=dict_row) as cur:
        gate = cur.execute("""
            SELECT *,clock_timestamp() AS now FROM scan_hosts WHERE host=%s FOR UPDATE
        """, (host,)).fetchone()
        if not gate or not gate["block_code"]:
            raise HTTPException(404, "No portal access hold matches this host.")
        if gate["block_code"] not in ROUTE_HOLDS:
            raise HTTPException(409, "This restriction requires manual review with the publisher.")
        if any(at and at > gate["now"] for at in (gate["lease_until"], gate["next_allowed"])):
            raise HTTPException(409, "The portal is busy or must finish its cooldown.")
        if cur.execute("""
            SELECT 1 FROM portal_route_revalidations
            WHERE host=%s AND started_at>clock_timestamp()-interval '10 minutes'
        """, (host,)).fetchone() is not None:
            raise HTTPException(409, "A recent portal revalidation is on cooldown.")
        row = cur.execute("""
            SELECT p.*,s.status AS source_status FROM scan_pages p JOIN sources s ON s.key=p.source_key
            WHERE p.scan_id=%s AND p.source_key=%s AND p.page_key=%s AND p.host=%s
        """, (review.scan_id, review.source_key, review.page_key, host)).fetchone()
        if not row or urlsplit(row["url"]).hostname != host:
            raise HTTPException(404, "No saved official checkpoint matches the requested route.")
        if row["source_status"] in {"user_disabled", "permission_required", "manual_only"}:
            raise HTTPException(409, "The source is disabled or its direct route requires manual access.")
        adapter, page = current_adapter(row)
        if adapter is None:
            raise HTTPException(409, "This saved route has no supported public revalidation method.")
        if cur.execute("""
            SELECT 1 FROM portal_listing_holds WHERE host=%s AND source_key=%s AND page_key=%s
                AND url=%s AND method='GET' AND cleared_at IS NULL AND cooldown_until>clock_timestamp()
        """, (host, review.source_key, page.key, page.url)).fetchone() is not None:
            raise HTTPException(409, "This listing also has an independent access hold.")
        if not host_slot_available(conn):
            raise HTTPException(409, "The local request limit has been reached. Wait for an active check to finish.")
        conn.execute("""
            UPDATE portal_route_revalidations SET state='failed',checked_at=clock_timestamp(),error_code='INTERRUPTED',
                detail='The earlier check did not finish within its lease.'
            WHERE host=%s AND state='checking'
        """, (host,))
        conn.execute("""
            INSERT INTO portal_route_revalidations
                (id,host,scan_id,source_key,page_key,url,original_block_code,permission_url,permission_summary,state)
            VALUES (%s,%s,%s,%s,%s,%s,%s,%s,%s,'checking')
        """, (token, host, review.scan_id, review.source_key, review.page_key, page.url, gate["block_code"],
              review_url, rationale))
        conn.execute("""
            UPDATE scan_hosts SET lease_token=%s,lease_until=clock_timestamp()+interval '180 seconds' WHERE host=%s
        """, (token, host))
    return token, adapter, page


@router.post("/{host}/revalidate")
def revalidate_route(host: str, review: RevalidationRequest):
    token, adapter, page = reserve_revalidation(host, review)
    fingerprint = None
    observations = None
    error = None
    detail = "The approved public listing responded and matched its adapter."
    delay = 2
    try:
        with single_listing_probe(page.url):
            fetched = adapter.fetch(page)
        if fetched.page != page or not re.fullmatch(r"[0-9a-f]{64}", fetched.content_fingerprint):
            raise FetchError("UNEXPECTED_RESPONSE", "The adapter did not confirm the selected listing identity.")
        fingerprint = fetched.content_fingerprint
        observations = len(fetched.data)
    except FetchError as exc:
        error, detail = exc.error_code, str(exc)[:800]
        delay = max(15, exc.retry_after_seconds or 0)
    except Exception:
        log.warning("Could not revalidate an official listing for %s.", host)
        error, detail = "REVALIDATION_ERROR", "The listing could not be checked. The existing hold remains."
    with transaction() as conn, conn.cursor(row_factory=dict_row) as cur:
        gate = cur.execute("""
            SELECT h.block_code,r.original_block_code,h.lease_token,s.status AS source_status,
                h.lease_until>clock_timestamp() AS lease_live
            FROM scan_hosts h JOIN portal_route_revalidations r USING(host)
            JOIN sources s ON s.key=r.source_key
            WHERE h.host=%s AND r.id=%s FOR UPDATE OF h,r,s
        """, (host, token)).fetchone()
        owned = gate and gate["lease_token"] == token and gate["lease_live"]
        same_hold = gate and gate["block_code"] == gate["original_block_code"]
        if not owned or not same_hold or gate["source_status"] in RESTRICTED_SOURCES:
            error, detail = "INTERRUPTED", "The hold or worker lease changed before validation finished."
        validated = error is None
        conn.execute("""
            UPDATE portal_route_revalidations SET state=%s,checked_at=clock_timestamp(),
                expires_at=CASE WHEN %s THEN clock_timestamp()+interval '24 hours' END,
                error_code=%s,detail=%s,observation_count=%s,fingerprint=%s
            WHERE id=%s AND state='checking'
        """, ("validated" if validated else "failed", validated, error, detail, observations, fingerprint, token))
        conn.execute("""
            UPDATE scan_hosts SET lease_token=NULL,lease_until=NULL,
                block_code=coalesce(%s,block_code),
                next_allowed=greatest(next_allowed,clock_timestamp()+%s*interval '1 second')
            WHERE host=%s AND lease_token=%s
        """, (error if owned and same_hold and error in ACCESS_BLOCKS - ROUTE_HOLDS else None,
              delay, host, token))
    return {"validated": validated, "error_code": error, "detail": detail, "observations": observations,
            "scope": "one_exact_listing", "host_hold_retained": True}


@dataclass(frozen=True)
class _Reservation:
    host: str
    token: UUID
    target: RouteTarget
    adapter: NICTenderAdapter
    page: PageSpec
    block_code: str
    last_seen: datetime
    assisted: bool


def _reserve_route(host, target, *, assisted):
    token = uuid4()
    with transaction() as conn, conn.cursor(row_factory=dict_row) as cur:
        gate = cur.execute("""
            SELECT *,clock_timestamp() AS now FROM scan_hosts WHERE host=%s FOR UPDATE
        """, (host,)).fetchone()
        if not gate:
            raise HTTPException(404, "No saved official checkpoint matches this host.")
        if gate["block_code"]:
            raise HTTPException(409, "This publisher has a host-wide access restriction.")
        if any(at and at > gate["now"] for at in (gate["lease_until"], gate["next_allowed"])):
            raise HTTPException(409, "The portal is busy or must finish its request interval.")
        row = cur.execute(f"""
            SELECT p.host,p.source_key,p.page_key,p.url,p.page_number,s.status AS source_status,
                r.block_code,r.method,r.last_seen_at,probe.last_attempted
            FROM scan_pages p JOIN sources s ON s.key=p.source_key
            JOIN portal_listing_holds r ON r.host=p.host AND r.source_key=p.source_key
              AND r.page_key=p.page_key AND r.url=p.url AND r.method=scan_listing_method(p.source_key,p.page_key)
            {PROBE_HISTORY}
            WHERE p.host=%s AND p.scan_id=%s AND p.source_key=%s AND p.page_key=%s
              AND r.cleared_at IS NULL AND r.cooldown_until>clock_timestamp()
            FOR UPDATE OF r
        """, (host, target.scan_id, target.source_key, target.page_key)).fetchone()
        if not row:
            raise HTTPException(404, "No active listing hold matches the saved checkpoint.")
        adapter, page = current_adapter(row, assisted=assisted)
        if adapter is None or row["block_code"] not in ROUTE_HOLDS:
            raise HTTPException(409, "This listing requires the publisher's manual workflow.")
        if assisted and row["block_code"] != "CAPTCHA_REQUIRED":
            raise HTTPException(409, "Assistance requires a confirmed CAPTCHA on this listing.")
        if row["last_attempted"] and row["last_attempted"] + timedelta(minutes=10) > gate["now"]:
            raise HTTPException(409, "This listing was checked recently. Wait for the check interval.")
        if not host_slot_available(conn):
            raise HTTPException(409, "The local request limit has been reached. Wait for an active check to finish.")
        conn.execute("""
            UPDATE scan_hosts SET lease_token=%s,lease_until=clock_timestamp()+%s WHERE host=%s
        """, (token, timedelta(seconds=240 if assisted else 60), host))
        event(conn, target.scan_id, "assisted_session_started" if assisted else "portal_probe_started",
              "Checking access for this saved public listing.", source=target.source_key, number=page.number)
    return _Reservation(host, token, target, adapter, page, row["block_code"], row["last_seen_at"], assisted)


def _save_assisted_page(conn, reservation, fetched):
    """An atomic one-page scan. Keep the original failure and do not schedule any follow-ups."""
    source, page = reservation.target.source_key, reservation.page
    adapter = reservation.adapter
    result = adapter.persist(conn, fetched)
    if result.tender_ids:
        from critical_app.scans_worker import queue_listing_verification
        # Record material listing revisions even though assisted capture is one
        # observation only. Normal reconciliation handles subsequent work.
        queue_listing_verification(conn, source, result.tender_ids, enqueue=False)
    scan_id, = conn.execute("""
        INSERT INTO scans(mode,status,finished_at) VALUES (%s,'completed',clock_timestamp()) RETURNING id
    """, ("quick" if page.key == "latest-home" else "comprehensive",)).fetchone()
    conn.execute("INSERT INTO scan_sources SELECT %s,key,key=%s FROM sources", (scan_id, source))
    conn.execute("""
        INSERT INTO scan_pages(scan_id,source_key,page_key,page_number,url,host,status,attempts,
            first_attempt,last_attempt,completed_at,content_fingerprint,parser_version,tender_ids,
            candidates,observation_count,byte_length,reported_results,scope_limit)
        VALUES (%s,%s,%s,%s,%s,%s,'completed',1,clock_timestamp(),clock_timestamp(),clock_timestamp(),
                %s,%s,%s,%s,%s,%s,%s,%s)
    """, (scan_id, source, page.key, page.number, page.url, reservation.host, fetched.content_fingerprint,
          adapter.parser_version, result.tender_ids, result.candidates, result.observation_count,
          fetched.byte_length, fetched.reported_results, fetched.scope_limit))
    claim = SimpleNamespace(scan_id=scan_id, source_key=source, page_key=page.key, url=page.url, number=page.number)
    save_listing_comparison(conn, claim, fetched, adapter.parser_version)
    event(conn, scan_id, "page_completed", "Saved one human-confirmed listing in an isolated browser session.",
          source=source, number=page.number, attempt=1)
    event(conn, scan_id, ASSISTED_SCAN_MARKER, "Completed a human-confirmed observation, not an automated run.")
    event(conn, scan_id, "scan_completed", ASSISTED_SCAN_COMPLETION)
    return scan_id


def _finish_route(reservation, fetched=None, error=None):
    host, page, target = reservation.host, reservation.page, reservation.target
    if error is None and (fetched is None or fetched.page != page or not isinstance(fetched.data, list)
                          or not re.fullmatch(r"[0-9a-f]{64}", fetched.content_fingerprint)):
        error = FetchError("UNEXPECTED_RESPONSE", "The adapter did not confirm the selected listing.")
    interrupted = {"validated": False, "error_code": "INTERRUPTED",
                   "detail": "The access policy, listing or request lease changed during the check."}
    key = (host, target.source_key, page.key, page.url)
    with transaction() as conn, conn.cursor(row_factory=dict_row) as cur:
        gate = cur.execute("""
            SELECT block_code FROM scan_hosts WHERE host=%s AND lease_token=%s
                AND lease_until>clock_timestamp() FOR UPDATE
        """, (host, reservation.token)).fetchone()
        if not gate:
            return interrupted
        row = cur.execute("""
            SELECT r.block_code,r.last_seen_at,s.status AS source_status,p.page_number
            FROM portal_listing_holds r JOIN sources s ON s.key=r.source_key
            JOIN scan_pages p ON p.host=r.host AND p.source_key=r.source_key AND p.page_key=r.page_key AND p.url=r.url
            WHERE r.host=%s AND r.source_key=%s AND r.page_key=%s AND r.url=%s
              AND r.method='GET' AND r.cleared_at IS NULL AND p.scan_id=%s
            FOR UPDATE OF r,s
        """, (*key, target.scan_id)).fetchone()
        delay = max(15, error.retry_after_seconds or 0) if error else 2
        hard_code = None
        if error and error.error_code in ACCESS_BLOCKS and (
            getattr(error, "host_restriction", False) or not is_route_hold(error.error_code, error.http_status)
        ):
            hard_code = error.error_code
        conn.execute("""
            UPDATE scan_hosts SET lease_token=NULL,lease_until=NULL,block_code=coalesce(block_code,%s),
                next_allowed=greatest(next_allowed,clock_timestamp()+%s)
            WHERE host=%s AND lease_token=%s
        """, (hard_code, timedelta(seconds=delay), host, reservation.token))
        supports = (reservation.adapter.supports_assisted_listing if reservation.assisted
                    else reservation.adapter.supports_listing_check)
        if (gate["block_code"] or not row or row["source_status"] in RESTRICTED_SOURCES
                or row["last_seen_at"] != reservation.last_seen or row["block_code"] != reservation.block_code
                or row["page_number"] != page.number or not supports(page)):
            return interrupted
        if error:
            code = error.error_code
            observed = code in ROUTE_HOLDS and not hard_code
            conn.execute("""
                UPDATE portal_listing_holds SET cooldown_until=greatest(cooldown_until,clock_timestamp()+%s),
                    block_code=coalesce(%s,block_code),last_seen_at=CASE WHEN %s THEN clock_timestamp() ELSE last_seen_at END
                WHERE host=%s AND source_key=%s AND page_key=%s AND url=%s AND method='GET'
            """, (timedelta(seconds=max(1800, delay)), code if observed else None, observed, *key))
            detail = str(error)[:800]
            event(conn, target.scan_id, "portal_probe_failed", detail, source=target.source_key,
                  number=page.number, code=code, http=error.http_status)
            return {"validated": False, "error_code": code, "detail": detail}
        if reservation.assisted:
            _save_assisted_page(conn, reservation, fetched)
            detail = (f"Saved {len(fetched.data)} observations from one human-confirmed listing. "
                      "The automated access cooldown remains.")
        else:
            conn.execute("""
                UPDATE portal_listing_holds SET cleared_at=clock_timestamp()
                WHERE host=%s AND source_key=%s AND page_key=%s AND url=%s AND method='GET'
            """, key)
            detail = "The public listing matched its adapter. Only this listing hold was cleared."
        conn.execute("""
            UPDATE scan_assistance a SET status='resolved',updated_at=clock_timestamp()
            FROM scan_pages p WHERE a.scan_id=p.scan_id AND a.source_key=p.source_key AND a.page_key=p.page_key
              AND p.host=%s AND p.source_key=%s AND p.page_key=%s AND p.url=%s AND a.status<>'resolved'
        """, key)
        event(conn, target.scan_id, "assisted_listing_saved" if reservation.assisted else "portal_probe_validated",
              detail, source=target.source_key, number=page.number)
        return {"validated": True, "error_code": None, "detail": detail, "observations": len(fetched.data)}


@router.post("/{host}/test-and-clear")
def test_and_clear(host: str, target: RouteTarget):
    reservation = _reserve_route(host, target, assisted=False)
    try:
        with single_listing_probe(reservation.page.url):
            fetched = reservation.adapter.fetch(reservation.page)
    except FetchError as error:
        return _finish_route(reservation, error=error)
    except Exception:
        error = FetchError("REVALIDATION_ERROR", "The listing could not be checked. The hold remains.")
        return _finish_route(reservation, error=error)
    return _finish_route(reservation, fetched=fetched)


@router.post("/{host}/assisted-session")
def start_assisted_session(host: str, target: RouteTarget):
    reservation = _reserve_route(host, target, assisted=True)

    def finish(tables, error):
        fetched = None
        if not error:
            try:
                fetched = reservation.adapter.parse_assisted_listing(reservation.page, tables)
            except FetchError as failure:
                error = failure
            except Exception:
                error = FetchError("PARSE_ERROR", "The public listing could not be validated.")
        return _finish_route(reservation, fetched, error)

    try:
        with single_listing_probe(reservation.page.url):
            rules = check_robots(reservation.page.url, reservation.adapter.robots_url, strict=True)
        organisation = reservation.adapter.assisted_organisation(reservation.page)
        if organisation:
            return browser_session.start(host, reservation.page, rules, finish, organisation=organisation)
        return browser_session.start(host, reservation.page, rules, finish)
    except FetchError as failure:
        result = _finish_route(reservation, error=failure)
    except Exception:
        result = _finish_route(reservation, error=FetchError("BROWSER_UNAVAILABLE", "Use the official manual workflow."))
    raise HTTPException(409, result["detail"])


@router.get("/{host}/assisted-session/{session_id}")
def assisted_session_status(host: str, session_id: UUID):
    status = browser_session.status(host, session_id)
    if not status:
        raise HTTPException(404, "The temporary browser session was not found.")
    return status


@router.post("/{host}/assisted-session/{session_id}")
def complete_assisted_session(host: str, session_id: UUID):
    status = browser_session.status(host, session_id, complete=True)
    if not status:
        raise HTTPException(404, "The temporary browser session was not found.")
    return status
