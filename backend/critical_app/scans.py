"""Scan planning, operator controls and snapshots of committed page checkpoints."""
from collections import Counter, defaultdict
from hashlib import sha256
import json
import re
from contextlib import contextmanager
from urllib.parse import parse_qsl, urlsplit
from uuid import UUID

from psycopg.rows import dict_row
from psycopg.types.json import Jsonb

from critical_app.adapters.gem import REGIONAL_GEM_STATES as REGIONAL_GEM_STATES
from critical_app.adapters.hites import API_HOST as HITES_API_HOST, LISTING_URLS as HITES_LISTING_URLS
from critical_app.adapters.hites import PUBLIC_HOST as HITES_PUBLIC_HOST
from critical_app.adapters.hll import ARCHIVE as HLL_ARCHIVE, ARCHIVE_FOLLOWUP_BATCH, PAGES as HLL_PAGES
from critical_app.adapters.hll import current_position as hll_position
from critical_app.adapters.punjab_institutions import ICMR_ADAPTER
from critical_app.adapters.types import PageSpec
from critical_app.database import database_engine
from critical_app.portal_route_policy import operation_hold_key_sql, route_block_code_sql
from critical_app.source_capabilities import DIRECT_OPT_IN_SOURCES

# An assisted capture writes a completed observational scan, not an automated
# queue. It must not replace the latest run eligible for bounded auto-retry.
ASSISTED_SCAN_MARKER = "assisted_scan"
ASSISTED_SCAN_COMPLETION = "The assisted scan was limited to one saved public route."
def automated_scan_sql(scan_id, *, full_coverage=False):
    """Build an internal SQL predicate over a trusted scan-id expression.

    Human capture supplies evidence, not automated coverage. The bounded
    canary checks a particular route but does not replace a full scan baseline.
    """
    canary = " OR e.kind='canary_scan'" if full_coverage else ""
    return f"""NOT EXISTS (
        SELECT FROM scan_events e WHERE e.scan_id={scan_id}
          AND (e.kind='{ASSISTED_SCAN_MARKER}' OR
               (e.kind='scan_completed' AND e.detail='{ASSISTED_SCAN_COMPLETION}'){canary})
    )"""


LATEST_AUTOMATED_SCAN_SQL = f"""
    SELECT s.id FROM scans s WHERE {automated_scan_sql('s.id')}
    ORDER BY s.started_at DESC,s.id DESC LIMIT 1
"""
MAX_PAGE_ATTEMPTS = 3
AUTOMATIC_PAGE_TRANSIENT_CODES = frozenset({
    'TIMEOUT', 'NETWORK_TIMEOUT', 'NETWORK_ERROR', 'DNS_FAILURE', 'CONNECTION_ERROR', 'HTTP_429',
    'HTTP_5XX', 'RATE_LIMITED', 'SOURCE_UNAVAILABLE', 'DATABASE_ERROR',
})

NUMBERED_TENDER_PAGES = {
    key: {(page.key, page.url): page.number - 1 for page in pages}
    for key, pages in (("hll", HLL_PAGES), ("icmr", ICMR_ADAPTER.pages))
}


class ScanConflict(Exception):
    pass


class ScanMissing(Exception):
    pass


@contextmanager
def transaction(*, snapshot=False):
    with database_engine().begin() as connection:
        if snapshot:
            connection.exec_driver_sql('SET TRANSACTION ISOLATION LEVEL REPEATABLE READ, READ ONLY')
        yield connection.connection.driver_connection


def event(conn, scan_id, kind, detail, *, source=None, number=None, code=None, http=None, attempt=None, retry_at=None):
    conn.execute('''INSERT INTO scan_events(scan_id,kind,detail,source_key,page_number,error_code,http_status,attempt,retry_at)
                    VALUES (%s,%s,%s,%s,%s,%s,%s,%s,%s)''',
                 (scan_id, kind, detail, source, number, code, http, attempt, retry_at))


def adapters():
    from critical_app.adapters import ADAPTERS
    return ADAPTERS


def scan_request_host(source_key, page):
    if source_key == 'hites' and page.url in HITES_LISTING_URLS:
        return HITES_API_HOST
    return urlsplit(page.url).hostname


def hites_api_listing_sql(page='p'):
    current, archive = HITES_LISTING_URLS
    return f"({page}.source_key='hites' AND {page}.url IN ('{current}','{archive}'))"


def scan_request_host_sql(page='p'):
    return f"(CASE WHEN {hites_api_listing_sql(page)} THEN '{HITES_API_HOST}' ELSE {page}.host END)"


def legacy_hites_gate_sql(page='p'):
    # Old HITES access failures were recorded against the public page's host.
    return f"LEFT JOIN scan_hosts legacy ON legacy.host='{HITES_PUBLIC_HOST}' AND {hites_api_listing_sql(page)}"


def scan_block_code_sql():
    return f"coalesce({route_block_code_sql()}, {route_block_code_sql(host_alias='legacy')})"


MODES = ('quick','deep','comprehensive','verify')

HITES_REGION_TERMS = {
    'punjab': {'bathinda', 'mohali', 'sas-nagar', 'mullanpur', 'new-chandigarh', 'sangrur',
               'patiala', 'amritsar', 'ludhiana', 'faridkot', 'nangal', 'punjab'},
    'chandigarh': {'chandigarh'},
    'haryana': {'jhajjar', 'haryana'},
    'jammu-and-kashmir': {'jammu', 'kashmir'},
    'himachal-pradesh': {'himachal', 'bilaspur'},
    'uttarakhand': {'uttarakhand', 'rishikesh'},
}


def mode_plans(conn, mode):
    registry = adapters()
    plans = {}
    deep_has_extra_pages = False
    for key, in conn.execute("""
        SELECT key FROM sources
        WHERE status NOT IN ('user_disabled','permission_required','manual_only')
          AND (key<>ALL(%s) OR direct_opt_in)
        ORDER BY key
    """, (sorted(DIRECT_OPT_IN_SOURCES),)):
        adapter = registry.get(key)
        if not adapter:
            continue
        if mode == 'quick':
            pages = adapter.plan()
        elif mode in {'deep', 'comprehensive'}:
            quick = adapter.plan()
            pages = list(quick)
            planned_keys = {page.key for page in quick}
            planner = getattr(adapter, 'plan_deep', None)
            if mode == 'comprehensive':
                planner = getattr(adapter, 'plan_comprehensive', planner)
            if planner is not None:
                expanded = planner()
                deep_has_extra_pages = deep_has_extra_pages or (bool(expanded) and getattr(adapter, 'deep_followups', False))
                if getattr(adapter, 'deep_replaces_quick', False) and expanded:
                    pages = list(expanded)
                    deep_has_extra_pages = deep_has_extra_pages or pages != quick
                else:
                    for page in expanded:
                        if page.key not in planned_keys:
                            pages.append(page)
                            planned_keys.add(page.key)
                            deep_has_extra_pages = True
        elif mode == 'verify' and hasattr(adapter, 'plan_verify') and hasattr(adapter, 'persist_verify'):
            pages = adapter.plan_verify(conn)
        else:
            continue
        if pages:
            plans[key] = pages
    if mode in {'deep', 'comprehensive'} and not deep_has_extra_pages:
        return {}
    return plans


def mode_options(conn):
    options = []
    for mode in MODES:
        plan = mode_plans(conn, mode)
        pages = sum(map(len, plan.values()))
        detail = f'{pages} planned page(s) across {len(plan)} supported portal(s).'
        if mode == 'deep':
            detail = f'{pages} starting page(s) across {len(plan)} supported portal(s). Supported searches discover more pages as they run.'
        if mode == 'comprehensive':
            detail = f'{pages} starting page(s) across {len(plan)} supported portal(s). Regional searches add accessible pages as they run.'
        if mode == 'verify':
            detail = f'Recheck previously observed candidates on supported mirrors ({pages} listing page(s)).'
        if not pages:
            detail = 'No supported page work is available for this mode.'
        options.append({'key':mode,'available':bool(pages),'detail':detail})
    return options


def regional_scan_plan(conn, regions, *, plans=None):
    from critical_app.adapters import gem

    regions = set(regions)
    allowed = {key for key, in conn.execute('SELECT key FROM sources WHERE region=ANY(%s)', (sorted(regions),))}
    if plans is None:
        plans = mode_plans(conn, 'comprehensive')
    # These shared sources carry both regional and nationwide searches. Apply their
    # own scope even if the catalog assigns a regional label to either publisher.
    allowed.difference_update({'gem', 'hites'})
    regional = {key: pages for key, pages in plans.items() if key in allowed}
    pages = []
    submitted = set()
    for page in plans.get('gem', ()):
        position = gem.GeMAdapter.regional_position(page)
        if position is None:
            continue
        query, _, begin, end, ordinal = position
        identity = (query.form, query.parent, query.value, begin, end, ordinal)
        if regions.intersection(query.applicable_regions) and identity not in submitted:
            pages.append(page)
            submitted.add(identity)
    if pages:
        regional['gem'] = pages
    terms = set().union(*(HITES_REGION_TERMS[key] for key in regions))
    hites_pages = [page for page in plans.get('hites', ()) if page.key.removeprefix('archive:') in terms]
    if hites_pages:
        regional['hites'] = hites_pages
    return regional


def start_scan(conn, mode='quick', *, page_plan=None, reconciles=None):
    # Serialize creation and reactivation (including historical run IDs). The partial
    # unique index is the database-level invariant even for another queue client.
    conn.execute('SELECT pg_advisory_xact_lock(712054302)')
    if conn.execute("SELECT id FROM scans WHERE status IN ('queued','running','paused')").fetchone():
        raise ScanConflict('A scan is already active. Open it to continue.')
    sources = conn.execute('SELECT key FROM sources ORDER BY key').fetchall()
    plans = mode_plans(conn, mode) if page_plan is None else page_plan
    if not any(plans.values()):
        raise ScanConflict('No supported page work is currently available for this scan mode.')
    requested_opt_in = {key for key in DIRECT_OPT_IN_SOURCES if plans.get(key)}
    if requested_opt_in:
        approved = {key for key, in conn.execute("""
            SELECT key FROM sources WHERE key=ANY(%s) AND direct_opt_in
                AND status NOT IN ('user_disabled','permission_required','manual_only')
        """, (sorted(requested_opt_in),))}
        if approved != requested_opt_in or not approved.issubset(adapters()):
            raise ScanConflict('Direct retrieval has not been enabled and approved for the requested source.')
    scan_id, = conn.execute("INSERT INTO scans(mode,status,reconciles_scan_id) VALUES (%s,'queued',%s) RETURNING id", (mode,reconciles)).fetchone()
    for key, in sources:
        pages = plans.get(key, [])
        conn.execute('INSERT INTO scan_sources VALUES (%s,%s,%s)', (scan_id, key, bool(pages)))
        for page in pages:
            host = scan_request_host(key, page)
            conn.execute('INSERT INTO scan_hosts(host) VALUES (%s) ON CONFLICT DO NOTHING', (host,))
            conn.execute(f'''INSERT INTO scan_pages(scan_id,source_key,page_key,page_number,url,host,status,error_code,detail)
                SELECT %s,p.source_key,p.page_key,%s,p.url,h.host,
                    CASE WHEN access.code IS NULL THEN 'pending' ELSE 'failed' END,
                    access.code,
                    CASE WHEN access.code IS NOT NULL THEN 'This listing requires manual attention before automated retrieval.' END
                FROM scan_hosts h
                CROSS JOIN (VALUES (%s::text,%s::text,%s::text)) p(source_key,page_key,url)
                {legacy_hites_gate_sql()}
                CROSS JOIN LATERAL (SELECT {scan_block_code_sql()} AS code) access
                WHERE h.host=%s''', (scan_id, page.number, key, page.key, page.url, host))
    event(conn, scan_id, 'scan_created', f'Queued the known pages of supported {mode} listings.')
    settle(conn, scan_id, 'queued')
    return scan_id


def settle(conn, scan_id, previous):
    """Called under the run lock after a transition. Empty queues can be incomplete."""
    if previous == 'cancelled':
        return
    statuses = {s for s, in conn.execute('SELECT DISTINCT status FROM scan_pages WHERE scan_id=%s', (scan_id,))}
    if statuses == {'completed'}:
        status = 'completed'
    elif previous == 'paused':
        status = 'paused'
    elif statuses.intersection({'pending', 'running'}):
        status = 'queued' if previous == 'queued' else 'running'
    elif statuses == {'paused'}:
        status = 'paused'
    elif 'completed' in statuses or 'paused' in statuses:
        status = 'partial'
    else:
        status = 'failed'
    if status != previous:
        terminal = status in ('completed', 'partial', 'failed')
        conn.execute('UPDATE scans SET status=%s, finished_at=CASE WHEN %s THEN clock_timestamp() END WHERE id=%s',
                     (status, terminal, scan_id))
        if terminal:
            event(conn, scan_id, 'scan_' + status, 'All planned pages committed.' if status == 'completed'
                  else 'The run stopped with unfinished pages. See source diagnostics.')


def retry_listing_sql():
    """Retry a transient failure or an exact scoped refusal once its gate allows access."""
    return f"""(p.status='failed'
        AND NOT (p.source_key='hites' AND p.error_code IS NOT DISTINCT FROM 'RESULT_SET_CHANGED')
        AND (
            p.retryable
            OR (coalesce(p.error_code,'') IN ('CAPTCHA_REQUIRED','ACCESS_DENIED') AND (
                h.block_code IS NOT DISTINCT FROM p.error_code
                OR legacy.block_code IS NOT DISTINCT FROM p.error_code
                OR (coalesce(p.http_status,200) IN (200,403) AND EXISTS (
                    SELECT FROM portal_listing_holds prior
                    WHERE prior.host IN (h.host,legacy.host) AND prior.source_key=p.source_key
                      AND {operation_hold_key_sql('prior', 'p.page_key')} AND prior.url=p.url
                      AND prior.method=scan_listing_method(p.source_key,p.page_key)
                ))
            ))
        )
        AND coalesce(p.retry_at<=now(),true) AND coalesce(greatest(h.next_allowed,legacy.next_allowed)<=now(),true))"""


PAGE_ROWS = f'''SELECT p.source_key,p.page_key AS key,p.page_number AS number,p.url,p.status,p.attempts,
    p.candidates,p.observation_count,p.byte_length,p.completed_at,p.error_code,p.detail,p.http_status,p.retry_at,
    p.last_attempt,p.parser_version,p.content_fingerprint,p.tender_ids,p.drift,p.listing_members,
    p.reported_results,p.scope_limit,
    (access.allowed AND {retry_listing_sql()}) AS can_retry,
    (p.status IN ('paused','deferred') AND access.allowed
       AND NOT EXISTS (SELECT 1 FROM scan_pages held WHERE {scan_request_host_sql('held')}={scan_request_host_sql()}
           AND held.status='failed' AND held.retry_at>now())) AS can_continue,
    {scan_block_code_sql()} AS block_code,
    NOT access.enabled AS source_restricted
    FROM scan_pages p JOIN sources s ON s.key=p.source_key
    LEFT JOIN scan_hosts h ON h.host={scan_request_host_sql()}
    {legacy_hites_gate_sql()}
    CROSS JOIN LATERAL (SELECT s.status NOT IN ('user_disabled','permission_required','manual_only')
        AND (s.key<>ALL(%s) OR s.direct_opt_in) AS enabled) policy
    CROSS JOIN LATERAL (SELECT {scan_block_code_sql()} IS NULL AND policy.enabled AS allowed, policy.enabled) access
    WHERE p.scan_id=%s ORDER BY p.source_key,p.page_number'''


def source_snapshot(source, pages, run_status):
    total = len(pages)
    complete = [p for p in pages if p['status'] == 'completed']
    missing = [p for p in pages if p['status'] != 'completed']
    failures = [p for p in missing if p['status'] == 'failed']
    failed = max(failures, key=lambda p: (p['last_attempt'] is not None, p['last_attempt']), default={})
    statuses = {p['status'] for p in missing}
    retries = sum(p['can_retry'] for p in pages)
    can_resume = run_status != 'cancelled' and any(p['can_retry'] or p['can_continue'] for p in missing)
    if not total:
        status, detail = 'unavailable', 'No supported page work for this portal in this scan mode.'
    elif not missing:
        status, detail = 'completed', 'All planned listing pages committed.'
    elif run_status == 'cancelled':
        status, detail = 'cancelled', 'Scan cancelled. Committed checkpoints were preserved.'
    elif run_status == 'paused':
        status, detail = 'paused', 'Scan paused. New retrievals are on hold.'
    elif 'running' in statuses:
        status, detail = 'running', 'A worker is retrieving a listing page.'
    elif 'pending' in statuses:
        status, detail = 'pending', 'Waiting for a worker and portal availability.'
    elif failed:
        status = 'partial' if complete else 'failed'
        if failed['error_code'] == 'CAPTCHA_REQUIRED':
            status = 'blocked_captcha'
        elif failed['error_code'] in ('HTTP_429','RATE_LIMITED') and not failed['can_retry']:
            status = 'rate_limited'
        detail = failed['detail']
    else:
        status, detail = 'paused', 'Unfinished pages are held for an explicit resume.'
    return {**source, 'status': status, 'detail': detail, 'pages_total': total, 'pages_completed': len(complete),
            'pages_remaining': len(missing), 'next_page': missing[0]['number'] if missing else None,
            'candidates': sum(p['candidates'] for p in complete), 'can_resume': can_resume,
            'can_retry': retries > 0 and run_status != 'cancelled', 'retryable_pages': retries if run_status != 'cancelled' else 0,
            'error_code': failed.get('error_code'), 'retry_at': failed.get('retry_at'),
            'last_checkpoint': max(complete, key=lambda p: p['completed_at'])['number'] if complete else None,
            'pages': pages}


def read_scan(conn, scan_id=None):
    with conn.cursor(row_factory=dict_row) as cur:
        if scan_id is None:
            scan = cur.execute("""SELECT * FROM scans ORDER BY
                (status IN ('queued','running','paused')) DESC,started_at DESC,id DESC LIMIT 1""").fetchone()
        else:
            scan = cur.execute('SELECT * FROM scans WHERE id=%s', (scan_id,)).fetchone()
        if not scan:
            return {'scan': None}
        scan_id = scan['id']
        pages = defaultdict(list)
        for row in cur.execute(PAGE_ROWS, (sorted(DIRECT_OPT_IN_SOURCES), scan_id)):
            pages[row['source_key']].append(row)
        records = cur.execute('''SELECT s.key,s.name,s.url FROM scan_sources ss JOIN sources s ON s.key=ss.source_key
            WHERE ss.scan_id=%s ORDER BY ss.supported DESC,s.name''', (scan_id,)).fetchall()
        sources = [source_snapshot(s, pages[s['key']], scan['status']) for s in records]
        superseded = cur.execute('''SELECT EXISTS(SELECT FROM scans WHERE started_at>%s AND
            (mode<>'reconcile' OR status IN ('queued','running','paused'))) AS changed''', (scan['started_at'],)).fetchone()['changed']
        covered = {row['source_key'] for row in cur.execute('''SELECT DISTINCT p.source_key FROM scan_pages p JOIN scans s
            ON s.id=p.scan_id WHERE s.mode='reconcile' AND s.started_at>%s AND s.status<>'cancelled' ''', (scan['started_at'],))}
        restarted = cur.execute("""SELECT EXISTS (
            SELECT 1 FROM scans s JOIN scan_pages p ON p.scan_id=s.id
            WHERE s.reconciles_scan_id=%s AND s.status<>'cancelled' AND p.source_key='hites'
        ) AS present""", (scan_id,)).fetchone()['present']
        latest = cur.execute('SELECT id FROM scans ORDER BY started_at DESC LIMIT 1').fetchone()['id']
        other_active = cur.execute("""SELECT EXISTS(SELECT FROM scans WHERE id<>%s
            AND status IN ('queued','running','paused')) AS present""", (scan_id,)).fetchone()['present']
        registry = adapters()
        for source in sources:
            adapter = registry.get(source['key'])
            if other_active or (scan_id != latest and scan['status'] not in ('failed','partial','queued','running','paused')):
                source['can_retry'] = source['can_resume'] = False
            quick = adapter.plan() if adapter else []
            source['rescan_pages'] = len(quick)
            source['can_rescan'] = (bool(quick) and latest == scan_id and scan['status'] in ('completed','cancelled')
                                    and all(_available_listing(cur, source['key'], page) for page in quick))
            source.update(page_location_evidence(source['key'], source['pages']))
            reconcile = reconciliation_plan(source)
            source['reconciliation_pages'] = [{'key':p.key,'number':p.number,'url':p.url} for p in reconcile]
            drift_restart = source['key'] == 'hites' and bool(hites_reconciliation_pages(source))
            if drift_restart:
                eligible = scan['status'] in ('completed','partial','failed') and not restarted and not other_active
            else:
                eligible = scan['status'] == 'completed' and not superseded and source['key'] not in covered
            source['can_reconcile'] = (eligible and bool(reconcile)
                                       and all(_available_listing(cur, source['key'], page) for page in reconcile))
        events = cur.execute('''SELECT at,source_key,page_number,kind,detail,error_code,http_status,attempt,retry_at
            FROM scan_events WHERE scan_id=%s ORDER BY id DESC LIMIT 100''', (scan_id,)).fetchall()
    return {'scan': {**scan, 'sources': sources, 'events': events,
                     **{key: sum(s[key] for s in sources) for key in ('pages_total','pages_completed','pages_remaining','retryable_pages')},
                     'can_pause': scan['status'] in ('queued','running'), 'can_resume': scan['status'] == 'paused',
                     'can_cancel': scan['status'] in ('queued','running','paused'), 'can_retry': any(s['can_retry'] for s in sources)}}


def scan_action(conn, scan_id: UUID, action: str, source_key: str | None):
    conn.execute('SELECT pg_advisory_xact_lock(712054302)')
    result = conn.execute('SELECT status FROM scans WHERE id=%s FOR UPDATE', (scan_id,)).fetchone()
    if not result:
        raise ScanMissing('Scan not found.')
    current, = conn.execute("""SELECT id FROM scans ORDER BY
        (status IN ('queued','running','paused')) DESC,started_at DESC,id DESC LIMIT 1""").fetchone()
    recovery = action in ('resume_source','retry_source','retry_failed') and result[0] in ('failed','partial')
    if current != scan_id and not recovery and action != 'reconcile_source':
        raise ScanConflict('Select the current scan or an eligible unfinished historical checkpoint.')
    if recovery and conn.execute("""SELECT 1 FROM scans WHERE id<>%s
            AND status IN ('queued','running','paused') LIMIT 1""", (scan_id,)).fetchone():
        raise ScanConflict('Finish the current scan before resuming historical checkpoints.')
    view = read_scan(conn, scan_id)['scan']
    scoped = action in ('resume_source','retry_source','reconcile_source','rescan_source')
    if scoped != bool(source_key):
        raise ScanConflict('Specify a source for source-level actions only.')
    sources = {s['key']:s for s in view['sources']}
    if scoped and source_key not in sources:
        raise ScanMissing('Source not found in this scan.')
    target = sources[source_key] if scoped else view
    flag = {'pause':'can_pause','cancel':'can_cancel','resume':'can_resume','resume_source':'can_resume',
            'retry_failed':'can_retry','retry_source':'can_retry','reconcile_source':'can_reconcile','rescan_source':'can_rescan'}[action]
    if not target[flag]:
        raise ScanConflict('This action is unavailable for the current checkpoints and portal restrictions.')
    if action == 'rescan_source':
        plan = adapters()[source_key].plan()
        fresh_id = start_scan(conn, 'quick', page_plan={source_key:plan})
        event(conn, fresh_id, 'source_rescan', f'Queued {len(plan)} current Quick Scan page(s) for this source. '
              f'Previous checkpoints remain in scan {scan_id}.', source=source_key)
        return fresh_id
    if action == 'reconcile_source':
        followup_id = start_scan(conn, 'reconcile', page_plan={source_key:reconciliation_plan(target)}, reconciles=scan_id)
        detail = (f'Restarting the changed HITES searches from their current base pages. Parent scan {scan_id}.'
                  if source_key == 'hites' and hites_reconciliation_pages(target)
                  else f'Checking only changed listing pages and their necessary overlap from scan {scan_id}.')
        event(conn, followup_id, 'reconciliation_started', detail, source=source_key)
        return followup_id
    if action == 'cancel':
        conn.execute("""UPDATE scan_pages SET status='cancelled',lease_token=NULL,lease_until=NULL,worker_id=NULL
            WHERE scan_id=%s AND status IN ('pending','running','paused','deferred')""", (scan_id,))
        conn.execute("UPDATE scans SET status='cancelled',finished_at=clock_timestamp() WHERE id=%s", (scan_id,))
        detail = 'Cancelled outstanding work and preserved completed pages.'
    elif action == 'pause':
        conn.execute("UPDATE scan_pages SET status='paused' WHERE scan_id=%s AND status='pending'", (scan_id,))
        conn.execute("UPDATE scans SET status='paused' WHERE id=%s", (scan_id,))
        detail = 'Paused new retrievals. A running page may finish its checkpoint.'
    else:
        selected = [target] if scoped else view['sources']
        queued = 0
        for source in selected:
            for page in source['pages']:
                eligible = (action == 'resume' and page['status'] == 'paused'
                            or action == 'resume_source' and (page['can_retry'] or page['can_continue'])
                            or action in ('retry_failed','retry_source') and page['can_retry'])
                if eligible and not page['source_restricted']:
                    conn.execute("""UPDATE scan_pages SET status='pending',error_code=NULL,detail=NULL,http_status=NULL,
                        retryable=false,retry_at=NULL WHERE scan_id=%s AND source_key=%s AND page_key=%s""",
                                 (scan_id, source['key'], page['key']))
                    queued += 1
        conn.execute("UPDATE scans SET status='running',finished_at=NULL WHERE id=%s", (scan_id,))
        settle(conn, scan_id, 'running')
        detail = f'Queued {queued} unfinished listing page(s).'
    event(conn, scan_id, action, detail, source=source_key)


def scan_history(conn, limit):
    with conn.cursor(row_factory=dict_row) as cur:
        rows = cur.execute('''SELECT s.*,count(p.page_key) AS pages_total,
            count(*) FILTER (WHERE p.status='completed') AS pages_completed FROM
            (SELECT * FROM scans ORDER BY started_at DESC LIMIT %s) s LEFT JOIN scan_pages p ON p.scan_id=s.id
            GROUP BY s.id,s.mode,s.status,s.started_at,s.finished_at,s.reconciles_scan_id ORDER BY s.started_at DESC''', (limit,)).fetchall()
    return {'scans':rows}


def scan_report(conn, scan_id):
    scan = read_scan(conn, scan_id)['scan']
    if not scan:
        raise ScanMissing('Scan not found.')
    pages = [p for source in scan['sources'] for p in source['pages'] if p['status'] == 'completed']
    tender_ids = {key for p in pages for key in p['tender_ids'] or []}
    events, = conn.execute('SELECT count(*) FROM scan_events WHERE scan_id=%s', (scan_id,)).fetchone()
    publication_evidence = []
    rows = conn.execute('''
        SELECT DISTINCT o.source_key, o.payload, member.value->>'hash'
        FROM scan_pages p CROSS JOIN LATERAL jsonb_array_elements(p.listing_members) member
        JOIN source_observations o ON o.source_key=p.source_key AND o.listing_url=p.url
          AND o.observation_key=member.value->>'key'
        WHERE p.scan_id=%s AND p.status='completed' AND (
            (p.source_key='hites' AND o.payload->>'kind' IN ('historical_archive','historical_archive_bid'))
            OR (p.source_key='hmscl' AND o.payload->>'kind'='rate_contract')
        )
        ORDER BY o.source_key, o.payload
    ''', (scan_id,))
    for source, payload, fingerprint in rows:
        encoded = json.dumps(payload, sort_keys=True, separators=(',', ':'), ensure_ascii=False).encode()
        if sha256(encoded).hexdigest() == fingerprint:
            publication_evidence.append({'source': source, **payload})
    return {'scan':scan, 'metrics':{'unique_candidate_ids':len(tender_ids),
            'observations':sum(p['observation_count'] for p in pages),'downloaded_bytes':sum(p['byte_length'] for p in pages),
            'planned_sources':sum(bool(s['pages_total']) for s in scan['sources']),
            'unavailable_sources':sum(not s['pages_total'] for s in scan['sources']), 'event_count':events},
            'publication_evidence':publication_evidence,
            'coverage':'Counts refer to the planned listing pages and committed responses. Source coverage can be partial.'}


def assistance_tasks(conn):
    with conn.cursor(row_factory=dict_row) as cur:
        tasks = cur.execute('''SELECT a.id,a.scan_id,a.source_key,s.name,p.url,p.page_number,a.page_key,
            a.reason,a.detected_at,a.status,a.updated_at,'manual_only' AS session_state,
            (SELECT c.page_number FROM scan_pages c WHERE c.scan_id=a.scan_id AND c.source_key=a.source_key AND
                c.status='completed' AND c.completed_at<=a.detected_at ORDER BY c.completed_at DESC LIMIT 1) AS last_checkpoint
            FROM scan_assistance a JOIN scan_pages p USING(scan_id,source_key,page_key) JOIN sources s ON s.key=a.source_key
            ORDER BY CASE a.status WHEN 'open' THEN 1 WHEN 'deferred' THEN 2 ELSE 3 END,a.detected_at DESC''').fetchall()
    return {'tasks':tasks}


def assistance_action(conn, task_id, action):
    row = conn.execute('''SELECT a.status,a.scan_id,a.source_key,p.page_number FROM scan_assistance a
            JOIN scan_pages p USING(scan_id,source_key,page_key) WHERE a.id=%s FOR UPDATE OF a''', (task_id,)).fetchone()
    if not row:
        raise ScanMissing('Manual assistance task not found.')
    previous, scan_id, source, page = row
    changes = {'defer':('deferred',{'open'}), 'resolve':('resolved',{'open','deferred'}), 'reopen':('open',{'deferred','resolved'})}
    result, allowed = changes[action]
    if previous not in allowed:
        raise ScanConflict('This manual task has already changed. Refresh its status.')
    conn.execute('UPDATE scan_assistance SET status=%s,updated_at=clock_timestamp() WHERE id=%s',(result,task_id))
    event(conn, scan_id, 'assistance_'+result, f'Manual task marked {result}. The listing checkpoint remains incomplete.',
          source=source, number=page)
    return assistance_tasks(conn)


def save_listing_comparison(conn, claim, fetched, parser_version):
    """Compare parsed membership to the latest successful, like-for-like page read."""
    if not isinstance(fetched.data, list) or not all(isinstance(row, dict) and isinstance(row.get('key'), str)
                                                     and row['key'] for row in fetched.data):
        return  # Older/other adapter formats cannot supply stable notice identities.
    members = []
    for row in fetched.data:
        encoded = json.dumps(row, sort_keys=True, separators=(',',':'), ensure_ascii=False).encode()
        members.append({'key':row['key'], 'reference':row.get('reference'), 'hash':sha256(encoded).hexdigest()})
    previous = conn.execute('''SELECT scan_id,listing_members FROM scan_pages WHERE source_key=%s AND page_key=%s
        AND url=%s AND parser_version=%s AND status='completed' AND listing_members IS NOT NULL AND scan_id<>%s
        ORDER BY completed_at DESC LIMIT 1''', (claim.source_key,claim.page_key,claim.url,parser_version,claim.scan_id)).fetchone()
    drift = None
    if previous:
        drift = compare_members(previous[1], members, previous[0])
        if drift:
            event(conn, claim.scan_id, 'listing_changed',
                  f"Compared {drift['previous_count']} previous and {len(members)} current listing rows. "
                  f"Added {len(drift['added'])}, absent {len(drift['absent'])}, changed {len(drift['changed'])}, "
                  f"reordered {len(drift['reordered'])}.", source=claim.source_key, number=claim.number)
    conn.execute('''UPDATE scan_pages SET listing_members=%s,drift=%s WHERE scan_id=%s AND source_key=%s AND page_key=%s''',
                 (Jsonb(members), Jsonb(drift) if drift else None, claim.scan_id,claim.source_key,claim.page_key))


def compare_members(before, after, previous_scan):
    if before == after:
        return None
    # A record can occur more than once in a public listing. Preserve its multiplicity and order.
    def indexed(rows):
        indices = Counter()
        result = {}
        for row in rows:
            key = row['key']
            indices[key] += 1
            result[(key,indices[key])] = row
        return result

    old = indexed(before)
    new = indexed(after)
    kept_before = [key for key in old if key in new]
    kept_after = [key for key in new if key in old]
    positions = {key:i for i,key in enumerate(kept_before)}

    def evidence(row):
        return {'key':row['key'], 'reference':row['reference']}

    return {'previous_scan_id':str(previous_scan), 'previous_count':len(before), 'current_count':len(after),
            'added':[evidence(row) for key,row in new.items() if key not in old],
            'absent':[evidence(row) for key,row in old.items() if key not in new],
            'changed':[{**evidence(row),'before_hash':old[key]['hash'],'after_hash':row['hash']}
                       for key,row in new.items() if key in old and old[key]['hash'] != row['hash']],
            'reordered':[evidence(new[key]) for i,key in enumerate(kept_after) if positions[key] != i],
            'check_previous_boundary':bool(old and next(iter(old)) not in new),
            'check_next_boundary':bool(old and next(reversed(old)) not in new)}


def listing_position(source_key, page_key, url):
    if source_key == 'hll' and (number := hll_position(url)) and page_key == f'tenders-{number}':
        return (source_key, 'tenders'), number - 1
    # Public forms and session pagers can reuse a single URL for every result page.
    if source_key == 'hites':
        match = re.fullmatch(r'(current|archive:[a-z0-9-]+):page:([1-9][0-9]{0,3}):[a-f0-9]{64}', page_key)
        if match:
            return (source_key, match[1], url), int(match[2]) - 1
        return (source_key, page_key, url), 0
    if source_key == 'hll' and url == HLL_ARCHIVE:
        match = re.fullmatch(r'archive:([0-9]{1,8}):[a-f0-9]{64}', page_key)
        return (source_key, 'archive', url), int(match[1]) // ARCHIVE_FOLLOWUP_BATCH if match else 0
    if page_key.startswith('organisation:'):
        return (source_key, page_key, url), 0
    numbered_position = NUMBERED_TENDER_PAGES.get(source_key, {}).get((page_key, url))
    if numbered_position is not None:
        return (source_key, 'tenders'), numbered_position
    query, separator, ordinal = page_key.rpartition(':')
    if separator and ordinal.isascii() and ordinal.isdigit():
        if source_key == 'bps-gmc' and query == 'procurement-news' and 1 <= int(ordinal) <= 9999:
            return (source_key, query, url), int(ordinal) - 1
        if source_key == 'skims' and query in {'imports', 'purchase-i', 'purchase-ii'}:
            return (source_key, query), int(ordinal) - 1
        if ((source_key == 'gem' and query.startswith('deep:'))
                or (source_key == 'gem-global' and query == 'gte')
                or query.startswith(('closing-today:', 'closing-week:'))):
            return (source_key, query, url), int(ordinal) - 1
    if source_key == 'gem':
        return (source_key, page_key, url), 0
    # Current verified paginated endpoints use a zero-based `page` parameter. Preserve
    # all other query parameters, so independent procurement searches never share evidence.
    parts = urlsplit(url)
    parameters = parse_qsl(parts.query, keep_blank_values=True)
    numbers = [value for name,value in parameters if name == 'page']
    if numbers and (len(numbers) != 1 or not numbers[0].isascii() or not numbers[0].isdigit() or len(numbers[0]) > 9):
        return (url, ()), 0
    group = (parts.scheme,parts.netloc,parts.path,tuple(sorted((name,value) for name,value in parameters if name != 'page')))
    return group, int(numbers[0]) if numbers else 0


def page_location_evidence(source_key, pages):
    absent = defaultdict(list)
    occurrences = defaultdict(list)
    references = {}
    for page in pages:
        group,_ = listing_position(source_key, page['key'], page['url'])
        for notice in page.pop('listing_members') or []:
            key = (group,notice['key'])
            occurrences[key].append(page['number'])
            references[key] = notice['reference']
        drift = page['drift']
        if drift:
            for notice in drift['absent']:
                absent[(group,notice['key'],drift['previous_scan_id'])].append(page['number'])
    moved = []
    for page in pages:
        if page['drift']:
            group,_ = listing_position(source_key, page['key'], page['url'])
            for notice in page['drift']['added']:
                old_pages = absent.get((group,notice['key'],page['drift']['previous_scan_id']), [])
                for old in old_pages:
                    if old != page['number']:
                        moved.append({**notice,'from_page':old,'to_page':page['number']})
    duplicates = [{'key':key[1], 'reference':references[key], 'pages':sorted(set(numbers)), 'occurrences':len(numbers)}
                  for key,numbers in occurrences.items() if len(numbers)>1]
    return {'moved_references':moved,'duplicate_references':duplicates}


def reconciliation_plan(source):
    pages = source['pages']
    if source['key'] == 'hites':
        restart = hites_reconciliation_pages(source)
        if restart:
            return restart
    changes = [p for p in pages if p['status']=='completed' and p['drift']]
    if not changes:
        return []
    adapter = adapters().get(source['key'])
    if adapter is None:
        return []
    supported = {p.key:p for p in adapter.plan()}
    if hasattr(adapter,'plan_deep'):
        supported.update((p.key,p) for p in adapter.plan_deep())
    if hasattr(adapter,'accepts_page'):
        for saved in pages:
            page = PageSpec(saved['key'], saved['number'], saved['url'])
            if adapter.accepts_page(page):
                supported[page.key] = page
    slots = {listing_position(source['key'], p.key, p.url):p for p in supported.values()}
    observed = {p['key'] for p in pages if p['status']=='completed'}
    selected = {}
    for page in changes:
        spec = supported.get(page['key'])
        if not spec or (spec.number,spec.url,adapter.parser_version)!=(page['number'],page['url'],page['parser_version']):
            continue  # Never fetch a historical URL that is no longer in the current adapter plan.
        selected[spec.key] = spec
        group,position = listing_position(source['key'], spec.key, spec.url)
        drift = page['drift']
        # Include an adjacent page only for a lost boundary record when that page
        # was absent from this run. Never construct or guess a pagination URL.
        for offset, boundary in ((-1,'check_previous_boundary'),(1,'check_next_boundary')):
            adjacent = slots.get((group,position+offset))
            if drift[boundary] and adjacent and adjacent.key not in observed:
                selected[adjacent.key] = adjacent
        # Check the other observed location of a *new* overlap. A long-standing
        # duplicate by itself supplies no reason to repeatedly fetch the page.
        added_keys = {r['key'] for r in drift['added']}
        for duplicate in source['duplicate_references']:
            if duplicate['key'] in added_keys and page['number'] in duplicate['pages']:
                for sibling in pages:
                    if sibling['number'] in duplicate['pages']:
                        related = supported.get(sibling['key'])
                        if related and (related.url,related.number,adapter.parser_version)==(sibling['url'],sibling['number'],sibling['parser_version']):
                            selected[related.key] = related
    return sorted(selected.values(), key=lambda p:p.number)


def hites_reconciliation_pages(source):
    adapter = adapters().get('hites')
    if adapter is None:
        return []
    bases = {
        base for page in source['pages']
        if page['status'] == 'failed' and page['error_code'] == 'RESULT_SET_CHANGED'
        and (base := adapter.reconciliation_base(PageSpec(page['key'], page['number'], page['url']))) is not None
    }
    return sorted(bases, key=lambda page: page.number)


def _available_listing(cursor, source_key, page):
    row = cursor.execute(f"""
        SELECT coalesce(greatest(h.next_allowed,legacy.next_allowed) <= now(),true)
            AND coalesce(greatest(h.lease_until,legacy.lease_until) <= now(),true)
            AND {scan_block_code_sql()} IS NULL AND s.status NOT IN ('user_disabled','permission_required','manual_only')
            AND (s.key<>ALL(%s) OR s.direct_opt_in) AS allowed
        FROM sources s
        CROSS JOIN (VALUES (%s::text,%s::text,%s::text)) p(source_key,page_key,url)
        LEFT JOIN scan_hosts h ON h.host=%s
        {legacy_hites_gate_sql()}
        WHERE s.key=p.source_key
    """, (sorted(DIRECT_OPT_IN_SOURCES), source_key, page.key, page.url, scan_request_host(source_key, page))).fetchone()
    return bool(row and row['allowed'])
