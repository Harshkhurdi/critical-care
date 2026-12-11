"""Local scan worker. A page's evidence and fenced checkpoint share one transaction."""
import logging
import random
import signal
import threading
from dataclasses import dataclass
from datetime import timedelta
from time import monotonic
from urllib.parse import urlsplit
from uuid import UUID, uuid4

import psycopg
from psycopg.rows import dict_row
from sqlalchemy.exc import SQLAlchemyError

from critical_app.auto_verify_sources import AUTOMATIC_SOURCES
from critical_app.processing_metrics import measure, measure_job
from critical_app.adapters.aiims_jammu import IDENTITY_PREFIX as JAMMU_IDENTITY_PREFIX, JAMMU_RECORD_ENABLED
from critical_app.scans import adapters, event, save_listing_comparison, settle, transaction
from critical_app.verification_recovery import (
    HOLD_CODES, LATEST_JOB_SQL, OUTSIDE_TARGET_SQL, PORTALS_AVAILABLE_SQL, RECOVERY_WINDOW_SQL,
    TRANSIENT as VERIFICATION_TRANSIENT,
)

log = logging.getLogger(__name__)
LEASE_SECONDS = 90
HEARTBEAT_SECONDS = 5
MAX_CONCURRENT_HOSTS = 3
TRANSIENT = {'TIMEOUT','NETWORK_TIMEOUT','NETWORK_ERROR','DNS_FAILURE','CONNECTION_ERROR','HTTP_429',
             'HTTP_5XX','RATE_LIMITED','SOURCE_UNAVAILABLE','DATABASE_ERROR'}
ACCESS_BLOCKS = {'CAPTCHA_REQUIRED','AUTH_REQUIRED','ROBOTS_DISALLOWED','ACCESS_DENIED'}


@dataclass(frozen=True)
class Claim:
    scan_id: UUID
    source_key: str
    page_key: str
    number: int
    url: str
    host: str
    token: UUID
    attempts: int


def heartbeat(worker_id):
    with transaction() as conn:
        conn.execute('''INSERT INTO scan_workers VALUES (%s,clock_timestamp()) ON CONFLICT(id)
            DO UPDATE SET seen_at=EXCLUDED.seen_at''', (worker_id,))
        conn.execute("DELETE FROM scan_workers WHERE seen_at < now() - interval '1 day'")


def claim_page(worker_id):
    with transaction() as conn, conn.cursor(row_factory=dict_row) as cur:
        scan = cur.execute("""SELECT id,status FROM scans WHERE status IN ('queued','running','paused')
            FOR UPDATE SKIP LOCKED LIMIT 1""").fetchone()
        if not scan:
            return None
        scan_id = scan['id']
        expired = cur.execute("""UPDATE scan_pages SET status=%s, worker_id=NULL,lease_token=NULL,lease_until=NULL
            WHERE scan_id=%s AND status='running' AND lease_until <= clock_timestamp() RETURNING source_key,page_number""",
            ('paused' if scan['status']=='paused' else 'pending', scan_id)).fetchall()
        for page in expired:
            event(conn, scan_id, 'lease_expired', 'Recovered an unfinished page after its worker lease expired.',
                  source=page['source_key'], number=page['page_number'])
        if scan['status'] == 'paused':
            return None
        blocked = cur.execute("""UPDATE scan_pages p SET status='failed',error_code=h.block_code,
            detail='Automated access is on hold for this portal.' FROM scan_hosts h
            WHERE p.scan_id=%s AND p.status='pending' AND h.host=p.host AND h.block_code IS NOT NULL
            RETURNING source_key,page_number,error_code""", (scan_id,)).fetchall()
        for page in blocked:
            event(conn, scan_id, 'access_blocked', 'Automated access is on hold for this portal.',
                  source=page['source_key'], number=page['page_number'], code=page['error_code'])
        if blocked:
            settle(conn, scan_id, scan['status'])
        leased = cur.execute('SELECT count(*) AS n FROM scan_hosts WHERE lease_until > clock_timestamp()').fetchone()['n']
        if leased >= MAX_CONCURRENT_HOSTS:
            return None
        # Oldest source activity first, then its smallest unfinished page. Serialize
        # host access across sources and scans, including abandoned in-flight requests.
        page = cur.execute("""SELECT p.* FROM scan_pages p JOIN scan_hosts h USING(host)
            WHERE p.scan_id=%s AND p.status='pending' AND h.block_code IS NULL AND
                  (h.lease_until IS NULL OR h.lease_until <= clock_timestamp()) AND
                  (h.next_allowed IS NULL OR h.next_allowed <= clock_timestamp())
            ORDER BY (SELECT max(q.last_attempt) FROM scan_pages q WHERE q.scan_id=p.scan_id AND q.source_key=p.source_key)
                      NULLS FIRST,p.page_number,p.source_key FOR UPDATE OF p,h SKIP LOCKED LIMIT 1""", (scan_id,)).fetchone()
        if not page:
            return None
        token = uuid4()
        params = (token, timedelta(seconds=LEASE_SECONDS), worker_id, scan_id, page['source_key'], page['page_key'])
        cur.execute("""UPDATE scan_pages SET status='running',lease_token=%s,lease_until=clock_timestamp()+%s,
            worker_id=%s,attempts=attempts+1,first_attempt=coalesce(first_attempt,clock_timestamp()),last_attempt=clock_timestamp()
            WHERE scan_id=%s AND source_key=%s AND page_key=%s""", params)
        cur.execute('UPDATE scan_hosts SET lease_token=%s,lease_until=clock_timestamp()+%s WHERE host=%s',
                    (token, timedelta(seconds=LEASE_SECONDS), page['host']))
        cur.execute("UPDATE scans SET status='running' WHERE id=%s", (scan_id,))
        event(conn, scan_id, 'page_started', 'Retrieving the official listing.', source=page['source_key'],
              number=page['page_number'], attempt=page['attempts']+1)
        return Claim(scan_id, page['source_key'], page['page_key'], page['page_number'], page['url'],
                     page['host'], token, page['attempts']+1)


def lock_claim(conn, claim):
    scan = conn.execute('SELECT status,mode FROM scans WHERE id=%s FOR UPDATE', (claim.scan_id,)).fetchone()
    if scan is None:
        return None
    row = conn.execute("""SELECT 1 FROM scan_pages WHERE scan_id=%s AND source_key=%s AND page_key=%s
        AND status='running' AND lease_token=%s AND lease_until > clock_timestamp() FOR UPDATE""",
        (claim.scan_id, claim.source_key, claim.page_key, claim.token)).fetchone()
    # An expired token must never update evidence, page state, or a successor's gate.
    if row and scan[0] in ('running','paused'):
        return scan
    return None


def append_discovered_pages(conn, claim, adapter, followups, status):
    if not followups:
        return 0
    if len(followups) > 30 or not hasattr(adapter, "accepts_page"):
        raise ValueError("Unexpected additional pages from listing adapter.")
    added = 0
    for page in followups:
        if (page.key == claim.page_key or urlsplit(page.url).hostname != claim.host
                or not adapter.accepts_page(page)):
            raise ValueError("Additional page does not belong to this verified listing.")
        inserted = conn.execute("""
            INSERT INTO scan_pages(scan_id,source_key,page_key,page_number,url,host,status)
            VALUES (%s,%s,%s,%s,%s,%s,%s)
            ON CONFLICT (scan_id,source_key,page_key) DO NOTHING
        """, (claim.scan_id, claim.source_key, page.key, page.number, page.url, claim.host,
              "paused" if status == "paused" else "pending")).rowcount
        if not inserted:
            saved = conn.execute("""
                SELECT page_number,url FROM scan_pages WHERE scan_id=%s AND source_key=%s AND page_key=%s
            """, (claim.scan_id, claim.source_key, page.key)).fetchone()
            if saved != (page.number, page.url):
                raise ValueError("Additional page identity changed within a scan.")
        added += inserted
    return added


def queue_listing_verification(conn, source_key, tender_ids):
    available_portals = PORTALS_AVAILABLE_SQL.replace(":sources", "%(sources)s")
    return conn.execute(f"""
        WITH changed AS (
            SELECT current.id
            FROM source_observations current
            CROSS JOIN LATERAL (
                SELECT prior.payload FROM source_observations prior
                WHERE prior.source_key=current.source_key AND prior.observation_key=current.observation_key
                    AND coalesce(prior.reappeared_at,prior.observed_at)<transaction_timestamp()
                ORDER BY coalesce(prior.reappeared_at,prior.observed_at) DESC,prior.id DESC LIMIT 1
            ) previous
            WHERE current.source_key=%(source_key)s AND current.tender_id IS NOT NULL
                AND coalesce(current.reappeared_at,current.observed_at)=transaction_timestamp()
                AND EXISTS (
                    SELECT FROM unnest(ARRAY['url','listed_extension_date','listed_end_date','listed_closing',
                        'source_end_timestamp','linked_notices','unreviewed_related_count']) AS field(key)
                    WHERE current.payload->field.key IS DISTINCT FROM previous.payload->field.key
                )
            UNION
            SELECT id FROM source_observations o
            WHERE o.source_key='aiims-jammu' AND %(source_key)s='aiims-jammu'
                AND o.tender_id::text=ANY(%(tender_ids)s::text[])
                AND coalesce(o.reappeared_at,o.observed_at)=transaction_timestamp() AND o.payload->>'kind'='supplemental'
        ), added_jammu AS (
            SELECT DISTINCT o.tender_id FROM source_observations o
            WHERE o.source_key='aiims-jammu' AND %(source_key)s='aiims-jammu'
                AND o.tender_id::text=ANY(%(tender_ids)s::text[]) AND o.payload ? 'listing_title'
                AND o.observed_at=transaction_timestamp()
                AND NOT EXISTS (
                    SELECT FROM source_observations previous
                    WHERE previous.source_key=o.source_key AND previous.tender_id=o.tender_id
                      AND previous.observation_key=o.observation_key AND previous.payload ? 'listing_title'
                      AND previous.observed_at<o.observed_at
                )
        ), stamped AS (
            UPDATE source_observations o SET legal_change_at=clock_timestamp()
            FROM changed WHERE o.id=changed.id RETURNING o.tender_id,o.legal_change_at
        ), recorded AS (
            INSERT INTO verification_listing_changes(tender_id,changed_at)
            SELECT tender_id,max(legal_change_at) FROM stamped GROUP BY tender_id
            ON CONFLICT (tender_id) DO UPDATE SET changed_at=greatest(verification_listing_changes.changed_at,
                excluded.changed_at)
            RETURNING tender_id,changed_at
        )
        INSERT INTO verification_jobs(tender_id,action,reason)
        SELECT t.id, CASE WHEN changed.tender_id IS NULL AND refresh.due THEN 'recheck_status' ELSE 'verify' END,
           CASE WHEN changed.tender_id IS NOT NULL
            THEN 'Official listing evidence changed. Waiting for document checks.'
            WHEN refresh.due THEN 'A qualifying opportunity needs a fresh official status check.'
            ELSE 'Discovered through an official listing. Waiting for document checks.' END
        FROM tenders t LEFT JOIN recorded AS changed ON changed.tender_id=t.id
        LEFT JOIN added_jammu ON added_jammu.tender_id=t.id
        {LATEST_JOB_SQL}
        CROSS JOIN LATERAL (SELECT coalesce((%(source_key)s='gem' AND t.deadline_verified AND t.deadline>now()
             AND t.procurement_status IN ('open','unknown') AND t.deadline<=now()+interval '7 days'
             AND EXISTS(SELECT FROM verified_equipment_destinations d WHERE d.tender_id=t.id)
             AND (t.verification_at IS NULL OR t.verification_at<now()-CASE WHEN t.deadline<=now()+interval '3 days'
                  THEN interval '12 hours' ELSE interval '36 hours' END)),false) AS due) refresh
        WHERE %(automatic)s AND t.id::text=ANY(%(tender_ids)s::text[])
            AND t.review_state<>'excluded' AND {JAMMU_RECORD_ENABLED}
            AND t.procurement_status NOT IN ('cancelled','withdrawn')
            AND NOT {OUTSIDE_TARGET_SQL}
            AND {available_portals}
            AND coalesce(latest.error_code,'')<>ALL(%(hold)s)
            AND (
                latest.state IS DISTINCT FROM 'blocked' OR coalesce(latest.error_code=ANY(%(transient)s),false)
                OR (%(source_key)s='hites' AND t.source_key='hites' AND latest.error_code='UNSUPPORTED_ROUTE'
                    AND starts_with(t.url,'https://api.hllhites.com/data/HITES/')
                    AND EXISTS(SELECT FROM source_observations hites WHERE hites.tender_id=t.id
                        AND hites.source_key='hites' AND hites.payload->>'url'=t.url
                        AND hites.observed_at=transaction_timestamp()))
            )
            AND NOT EXISTS (SELECT FROM verification_steps s WHERE s.job_id=latest.id AND s.code=ANY(%(hold)s))
            AND NOT EXISTS (SELECT FROM pending_tender_legal_review p
                WHERE p.tender_id=t.id AND p.kind='amendment')
            AND (
                changed.tender_id IS NOT NULL AND (latest.id IS NULL OR latest.created_at<=changed.changed_at)
                OR added_jammu.tender_id IS NOT NULL
                OR changed.tender_id IS NULL AND (
                    refresh.due OR latest.id IS NULL AND {RECOVERY_WINDOW_SQL}
                    AND NOT (t.deadline_verified AND t.deadline<=now()) AND NOT t.auto_verification_conflict
                )
            )
            AND NOT EXISTS (SELECT FROM verification_jobs j WHERE j.tender_id=t.id
                  AND (j.state IN ('queued','running')
                       OR (changed.tender_id IS NULL AND refresh.due AND j.action='recheck_status'
                           AND j.finished_at>=now()-interval '12 hours')))
        ON CONFLICT DO NOTHING
    """, {"source_key": source_key, "automatic": source_key in AUTOMATIC_SOURCES, "tender_ids": tender_ids,
          "sources": list(AUTOMATIC_SOURCES), "hold": list(HOLD_CODES),
          "transient": list(VERIFICATION_TRANSIENT)}).rowcount


def finish_page(claim, adapter, fetched):
    with transaction() as conn:
        owner = lock_claim(conn, claim)
        # The portal gate belongs to the request, even if an operator cancelled the page.
        # A subsequently leased host carries another token and cannot be touched here.
        conn.execute("""UPDATE scan_hosts SET lease_token=NULL,lease_until=NULL,
            next_allowed=greatest(next_allowed,clock_timestamp()+interval '2 seconds')
            WHERE host=%s AND lease_token=%s""", (claim.host, claim.token))
        if owner is None:
            return False
        status,mode = owner
        if mode == 'verify':
            result = adapter.persist_verify(conn, fetched)
        else:
            result = adapter.persist(conn, fetched)
            save_listing_comparison(conn, claim, fetched, adapter.parser_version)
        if (mode in {"quick", "deep", "comprehensive", "reconcile"} or
                mode == "verify" and claim.source_key == "aiims-jammu") and result.tender_ids:
            queued = queue_listing_verification(conn, claim.source_key, result.tender_ids)
            if queued:
                event(conn, claim.scan_id, 'verification_queued',
                      f'Queued {queued} candidate(s) for official verification.', source=claim.source_key)
        if mode in {'deep', 'comprehensive'} or mode == 'quick' and getattr(adapter, 'quick_followups', False):
            with measure("pagination"):
                followups = fetched.followups
                if followups and hasattr(adapter, 'pending_followups'):
                    followups = adapter.pending_followups(conn, followups)
                added = append_discovered_pages(conn, claim, adapter, followups, status)
            if added:
                event(conn, claim.scan_id, 'pages_discovered',
                      f'Added {added} additional official result page(s).', source=claim.source_key, number=claim.number)
        conn.execute("""UPDATE scan_pages SET status='completed', completed_at=clock_timestamp(),lease_token=NULL,
            lease_until=NULL,worker_id=NULL,content_fingerprint=%s,parser_version=%s,tender_ids=%s,
            candidates=%s,observation_count=%s,byte_length=%s,reported_results=%s,scope_limit=%s
            WHERE scan_id=%s AND source_key=%s AND page_key=%s""",
            (fetched.content_fingerprint, adapter.parser_version, result.tender_ids, result.candidates,
             result.observation_count, fetched.byte_length, fetched.reported_results, fetched.scope_limit,
             claim.scan_id, claim.source_key, claim.page_key))
        event(conn, claim.scan_id, 'page_completed', f'Committed {result.observation_count} listing observations and '
              f'{result.candidates} candidate(s).', source=claim.source_key, number=claim.number, attempt=claim.attempts)
        settle(conn, claim.scan_id, status)
        return True


def fail_page(claim, code, detail, *, http=None, retry_after=None):
    transient = code in TRANSIENT or code == 'HTTP_ERROR' and http is not None and (http in (408,429) or 500 <= http < 600)
    with transaction() as conn:
        owner = lock_claim(conn, claim)
        delay = min(1800, 5 * 2**min(9, claim.attempts-1)) + random.uniform(0, 2)
        # Treat Retry-After as a minimum, even when longer than local backoff.
        seconds = max(delay, retry_after or 0)
        retry_at = None
        if transient:
            retry_at, = conn.execute('SELECT clock_timestamp()+%s', (timedelta(seconds=seconds),)).fetchone()
        host_updated = conn.execute("""UPDATE scan_hosts SET lease_token=NULL,lease_until=NULL,
            next_allowed=greatest(next_allowed,%s),block_code=coalesce(block_code,%s)
            WHERE host=%s AND lease_token=%s RETURNING host""",
            (retry_at, code if code in ACCESS_BLOCKS else None, claim.host, claim.token)).fetchone()
        if host_updated and code == 'CAPTCHA_REQUIRED':
            conn.execute('''INSERT INTO scan_assistance(scan_id,source_key,page_key,reason) VALUES (%s,%s,%s,%s)
                ON CONFLICT DO NOTHING''', (claim.scan_id, claim.source_key, claim.page_key, detail))
        if owner is None:
            if host_updated and (code in ACCESS_BLOCKS or transient):
                event(conn, claim.scan_id, 'host_restricted', detail, source=claim.source_key, number=claim.number,
                      code=code, http=http, attempt=claim.attempts, retry_at=retry_at)
            return False
        status,mode = owner
        conn.execute("""UPDATE scan_pages SET status='failed',lease_token=NULL,lease_until=NULL,worker_id=NULL,
            error_code=%s,detail=%s,http_status=%s,retry_at=%s,retryable=%s
            WHERE scan_id=%s AND source_key=%s AND page_key=%s""", (code, detail, http, retry_at, transient,
                                                                   claim.scan_id, claim.source_key, claim.page_key))
        separate_nic_window = claim.page_key.startswith(("closing-today:", "closing-week:")) or claim.page_key == "latest-home"
        independent_query = (mode in {"deep", "comprehensive"}
                             and (separate_nic_window or claim.source_key == "gem" and claim.page_key.startswith("deep:"))
                             and code not in ACCESS_BLOCKS
                             and code not in {"HTTP_429", "RATE_LIMITED"} and http != 429)
        independent_jammu_file = (claim.source_key == 'aiims-jammu' and claim.page_key.startswith(JAMMU_IDENTITY_PREFIX)
                                  and code not in ACCESS_BLOCKS and code != "RATE_LIMITED" and http != 429)
        if independent_jammu_file:
            query_prefix = claim.page_key
        else:
            query_prefix = (claim.page_key.rsplit(":", 1)[0] + ":" if ":" in claim.page_key else claim.page_key) if independent_query else ""
        conn.execute("""UPDATE scan_pages SET status='deferred' WHERE scan_id=%s AND source_key=%s
            AND status IN ('pending','paused') AND left(page_key,length(%s))=%s
        """, (claim.scan_id, claim.source_key, query_prefix, query_prefix))
        event(conn, claim.scan_id, 'page_failed', detail, source=claim.source_key, number=claim.number,
              code=code, http=http, attempt=claim.attempts, retry_at=retry_at)
        settle(conn, claim.scan_id, status)
        return True


def process_one(worker_id):
    claim = claim_page(worker_id)
    if not claim:
        return False
    adapter = adapters().get(claim.source_key)
    if adapter is None:
        fail_page(claim, 'UNSUPPORTED_SOURCE', 'The adapter for this saved page is unavailable.')
        return True
    with measure_job("scan_page", f"{claim.scan_id}:{claim.page_key}", claim.source_key, claim.attempts):
        process_claim(claim, adapter)
    return True


def process_claim(claim, adapter):
    from critical_app.adapters import FetchError, PageSpec

    try:
        with measure("listing_fetch_and_parse") as stage:
            fetched = adapter.fetch(PageSpec(key=claim.page_key, number=claim.number, url=claim.url))
            stage["byte_length"] = fetched.byte_length
        with measure("database_persistence") as stage:
            stage["success"] = finish_page(claim, adapter, fetched)
    except FetchError as exc:
        # Adapter errors use fixed, sanitized diagnostics without third-party body, cookie or query data.
        fail_page(claim, exc.error_code, str(exc)[:800], http=exc.http_status, retry_after=exc.retry_after_seconds)
    except (psycopg.Error, SQLAlchemyError):
        fail_page(claim, 'DATABASE_ERROR', 'The page transaction failed. Its checkpoint and evidence were rolled back.')
    except Exception:
        fail_page(claim, 'ADAPTER_ERROR', 'The listing adapter failed unexpectedly. Inspect the adapter before retrying.')


def main():
    from critical_app.attachments import process_one_attachment
    from critical_app.auto_verify import reconcile_unverified_candidates, run_one_verification
    from critical_app.database import database_engine

    logging.basicConfig(level=logging.INFO, format='%(asctime)s %(levelname)s %(message)s')
    worker_id = uuid4()
    stop = threading.Event()
    signal.signal(signal.SIGTERM, lambda *_: stop.set())
    signal.signal(signal.SIGINT, lambda *_: stop.set())

    def pulse():
        while not stop.is_set():
            try:
                heartbeat(worker_id)
            except (psycopg.Error, SQLAlchemyError, ValueError):
                log.warning('Heartbeat unavailable. Check the local database and migrations.')
            stop.wait(HEARTBEAT_SECONDS)

    def maintain():
        from critical_app.operations import maintenance_tick
        while not stop.is_set():
            try:
                maintenance_tick()
            except (psycopg.Error, SQLAlchemyError, ValueError):
                log.warning('Storage maintenance unavailable. Check the local database and migrations.')
            stop.wait(60)

    def verify():
        next_reconciliation = 0.0
        while not stop.is_set():
            try:
                now = monotonic()
                if now >= next_reconciliation:
                    next_reconciliation = now + 30
                    with database_engine().begin() as conn:
                        reconcile_unverified_candidates(conn)
                verified = run_one_verification()
                inspected = process_one_attachment() if not stop.is_set() else False
                if not verified and not inspected:
                    stop.wait(1)
            except (psycopg.Error, SQLAlchemyError, ValueError):
                log.warning('Verification queue unavailable. Reconnecting to the local database.')
                stop.wait(5)

    maintenance = threading.Thread(target=maintain, name='storage-maintenance', daemon=True)
    maintenance.start()
    thread = threading.Thread(target=pulse, name='scan-heartbeat', daemon=True)
    thread.start()
    verification = threading.Thread(target=verify, name='official-verification', daemon=True)
    verification.start()
    from critical_app.scan_schedule import enqueue_due_scan
    next_schedule_check = 0.0
    try:
        while not stop.is_set():
            try:
                now = monotonic()
                if now >= next_schedule_check:
                    next_schedule_check = now + 30
                    enqueue_due_scan()
                if not process_one(worker_id):
                    stop.wait(1)
            except (psycopg.Error, SQLAlchemyError, ValueError):
                log.warning('Scan queue unavailable. Reconnecting to the local database.')
                stop.wait(5)
    finally:
        stop.set()
        thread.join(timeout=6)
        verification.join(timeout=6)
        try:
            with transaction() as conn:
                conn.execute('DELETE FROM scan_workers WHERE id=%s', (worker_id,))
        except (psycopg.Error, SQLAlchemyError, ValueError):
            pass  # A dead worker's heartbeat expires independently.


if __name__ == '__main__':
    main()
