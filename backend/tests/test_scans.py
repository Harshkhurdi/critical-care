from concurrent.futures import ThreadPoolExecutor
from uuid import UUID, uuid4

import pytest

from critical_app import scans
from critical_app import auto_verify
from critical_app import scans_worker as worker
from critical_app.adapters import FetchError, FetchedPage, PageSpec, PersistedPage
from critical_app.adapters.gem import GeMAdapter
from critical_app.adapters.hll import PAGES as HLL_PAGES
from critical_app.adapters.punjab_institutions import ICMR_ADAPTER
from tests.test_foundation import client, migrate, test_schema  # noqa: F401


def test_verified_institutional_pages_share_adjacent_reconciliation_boundaries():
    for source, pages in (("hll", HLL_PAGES), ("icmr", ICMR_ADAPTER.pages)):
        assert len(pages) > 4
        assert [scans.listing_position(source, page.key, page.url) for page in pages] == [
            ((source, "tenders"), index) for index in range(len(pages))
        ]
        assert scans.listing_position(source, pages[-1].key, "https://example.invalid/other")[0] != (source, "tenders")


class Listing:
    """A known listing plan, with no network access or writes outside the test schema."""
    parser_version = 'test-v1'

    def __init__(self, source, count):
        self.source = source
        self.count = count
        self.fetch_error = None
        self.abort_persist = False

    def plan(self):
        return [PageSpec(str(n), n, f'https://{self.source}.invalid/list/{n}') for n in range(1, self.count+1)]

    def fetch(self, page):
        if self.fetch_error:
            raise self.fetch_error
        return FetchedPage([{'id':page.key}], 100, 'test-content-hash')

    def persist(self, conn, fetched):
        key = fetched.data[0]['id']
        conn.execute('''INSERT INTO source_observations(source_key,listing_url,observation_key,payload,content_hash)
                        VALUES(%s,%s,%s,'{}',%s) ON CONFLICT DO NOTHING''',
                     (self.source, f'https://{self.source}.invalid/list/{key}', key, fetched.content_fingerprint))
        if self.abort_persist:
            raise RuntimeError('test exception after observation write')
        return PersistedPage(1, 1, [key])


@pytest.fixture
def catalog(test_schema, monkeypatch):
    migrate()
    registry = {}
    monkeypatch.setattr(scans, 'adapters', lambda:registry)
    monkeypatch.setattr(worker, 'adapters', lambda:registry)

    def register(source, count):
        with scans.transaction() as conn:
            conn.execute('INSERT INTO sources(key,name,url) VALUES(%s,%s,%s)',
                         (source, source, f'https://{source}.invalid/'))
        registry[source] = Listing(source, count)
        return registry[source]
    return register


def start(client):
    response = client.post('/scans', json={'mode':'quick'})
    assert response.status_code == 200, response.text
    return UUID(response.json()['scan']['id'])


def action(client, scan_id, name, source=None):
    payload = {'action':name}
    if source:
        payload['source_key'] = source
    return client.post(f'/scans/{scan_id}/actions', json=payload)


def snapshot(client):
    response = client.get('/scans/latest')
    assert response.status_code == 200, response.text
    return response.json()['scan']


def expire_gates():
    with scans.transaction() as conn:
        conn.execute("UPDATE scan_hosts SET next_allowed=now()-interval '1 second'")
        conn.execute("UPDATE scan_pages SET retry_at=now()-interval '1 second' WHERE retry_at IS NOT NULL")


def test_explicit_direct_plan_requires_opt_in_and_permitted_status(catalog):
    listing = catalog('aiims-bathinda', 1)
    plan = {listing.source: listing.plan()}
    with scans.transaction() as conn:
        with pytest.raises(scans.ScanConflict, match='Direct retrieval'):
            scans.start_scan(conn, page_plan=plan)
        conn.execute("UPDATE sources SET direct_opt_in=true,status='permission_required'")
        with pytest.raises(scans.ScanConflict, match='Direct retrieval'):
            scans.start_scan(conn, page_plan=plan)
        assert conn.execute("SELECT count(*) FROM scans").fetchone() == (0,)
        conn.execute("UPDATE sources SET status='unscanned'")
        assert scans.start_scan(conn, page_plan=plan)


def test_changed_official_listing_requeues_recent_verification(catalog):
    import psycopg.types.json

    catalog("gem", 1)
    with scans.transaction() as conn:
        tender_id = conn.execute("""INSERT INTO tenders(identity_namespace,official_id,title,source_key,url)
            VALUES('gem:test','GEM/2026/B/1234567','Syringe pump','gem','https://gem.invalid/1')
            RETURNING id""").fetchone()[0]
        conn.execute("""INSERT INTO verification_jobs(tender_id,action,state,finished_at)
            VALUES(%s,'verify','partial',now())""", (tender_id,))
        conn.execute("""INSERT INTO source_observations(source_key,listing_url,observation_key,payload,content_hash,tender_id)
            VALUES('gem','https://gem.invalid/list','test',%s,'first',%s)""",
            (psycopg.types.json.Jsonb({"listed_end_date": "2026-11-29", "title": "Syringe pump"}), tender_id))

    with scans.transaction() as conn:
        conn.execute("""INSERT INTO source_observations(source_key,listing_url,observation_key,payload,content_hash,tender_id)
            VALUES('gem','https://gem.invalid/list','test',%s,'cosmetic',%s)""",
            (psycopg.types.json.Jsonb({"listed_end_date": "2026-11-29", "title": "Syringe   pump"}), tender_id))
        assert worker.queue_listing_verification(conn, "gem", [str(tender_id)]) == 0

    with scans.transaction() as conn:
        conn.execute("""INSERT INTO source_observations(source_key,listing_url,observation_key,payload,content_hash,tender_id)
            VALUES('gem','https://gem.invalid/list','test',%s,'extended',%s)""",
            (psycopg.types.json.Jsonb({"listed_end_date": "2026-11-29", "listed_extension_date": "2026-12-08"}), tender_id))
        # An assisted one-page observation records legal change evidence but
        # leaves enqueueing to ordinary reconciliation.
        assert worker.queue_listing_verification(conn, "gem", [str(tender_id)], enqueue=False) == 0
        assert conn.execute("SELECT changed_at IS NOT NULL FROM verification_listing_changes WHERE tender_id=%s",
                            (tender_id,)).fetchone() == (True,)
        assert conn.execute("SELECT count(*) FROM verification_jobs WHERE tender_id=%s",
                            (tender_id,)).fetchone() == (1,)
        assert worker.queue_listing_verification(conn, "gem", [str(tender_id)]) == 1
        assert worker.queue_listing_verification(conn, "gem", [str(tender_id)]) == 0


def test_saved_replay_does_not_suppress_soon_closing_status_refresh(catalog):
    catalog("gem", 1)
    with scans.transaction() as conn:
        tender_id = conn.execute("""INSERT INTO tenders(identity_namespace,official_id,title,source_key,url,
            review_state,procurement_status,deadline,deadline_verified,verification_at)
            VALUES('fixture','GEM/2026/B/1234567','Syringe pump','gem','https://gem.invalid/1',
                'confirmed','open',now()+interval '2 days',true,now()-interval '16 hours') RETURNING id""").fetchone()[0]
        conn.execute("""INSERT INTO tender_items(tender_id,item_key,description,category_key,classification,evidence,evidence_url)
            VALUES(%s,'pump','Syringe pump','INFUSION_PUMPS','confirmed','Official item','https://gem.invalid/1')""", (tender_id,))
        conn.execute("""INSERT INTO tender_regions(tender_id,region_key,evidence,evidence_url)
            VALUES(%s,'punjab','Delivery evidence','https://gem.invalid/1')""", (tender_id,))
        conn.execute("""INSERT INTO verification_jobs(tender_id,action,state,finished_at)
            VALUES(%s,'reprocess_saved','complete',now())""", (tender_id,))
        assert worker.queue_listing_verification(conn, "gem", [str(tender_id)]) == 1
        assert worker.queue_listing_verification(conn, "gem", [str(tender_id)]) == 0
        assert conn.execute("SELECT action FROM verification_jobs WHERE state='queued'").fetchone() == ("recheck_status",)


def test_return_to_previous_listing_value_survives_an_inflight_job(catalog):
    catalog("gem", 1)
    adapter = GeMAdapter()
    page = adapter.plan()[0]
    def record(day):
        notice = {"reference": "GEM/2026/B/1234567", "key": "bid", "listed_end_date": day,
                  "url": "https://bidplus.gem.gov.in/showbidDocument/12345", "categories": ["INFUSION_PUMPS"]}
        with scans.transaction() as conn:
            result = adapter.persist(conn, FetchedPage([notice], 10, "example", page))
            return result.tender_ids, worker.queue_listing_verification(conn, "gem", result.tender_ids)

    tender_ids, queued = record("2026-11-29")
    assert queued == 1
    assert record("2026-12-01") == (tender_ids, 0)
    assert record("2026-11-29") == (tender_ids, 0)
    with scans.transaction() as conn:
        assert conn.execute("SELECT count(*),count(reappeared_at) FROM source_observations").fetchone() == (2, 1)
        conn.execute("UPDATE verification_jobs SET state='partial',finished_at=clock_timestamp()")
    claim = auto_verify.claim()
    assert claim and str(claim["tender"]["id"]) == tender_ids[0]
    assert "fresh check" in claim["job"]["reason"]


def test_controls_modes_and_heartbeat(catalog, client):
    catalog('one', 2)
    catalog('two', 1)
    assert snapshot(client) is None
    assert client.post('/scans', json={'mode':'deep'}).status_code == 409
    assert client.post('/scans', json={'mode':'quick'}, headers={'Origin':'https://foreign.invalid'}).status_code == 403
    assert client.post('/scans', json={'mode':'quick'}, headers={'Sec-Fetch-Site':'cross-site'}).status_code == 403
    with ThreadPoolExecutor(max_workers=2) as pool:
        responses = list(pool.map(lambda _:client.post('/scans', json={'mode':'quick'}).status_code, range(2)))
    assert sorted(responses) == [200,409]
    run = snapshot(client)
    assert run['status'] == 'queued' and run['pages_total'] == 3
    uid = run['id']
    assert action(client, uid, 'pause').json()['scan']['status'] == 'paused'
    assert worker.claim_page(uuid4()) is None
    assert action(client, uid, 'resume_source', 'two').status_code == 200
    assert worker.process_one(uuid4())
    sources = {s['key']:s for s in snapshot(client)['sources']}
    assert sources['one']['status'] == 'paused' and sources['two']['status'] == 'completed'
    assert snapshot(client)['status'] == 'partial'
    assert action(client, uid, 'resume_source', 'one').status_code == 200
    claim = worker.claim_page(uuid4())
    assert claim.number == 1
    assert action(client, uid, 'cancel').json()['scan']['pages_completed'] == 1
    assert not worker.fail_page(claim, 'DATABASE_ERROR', 'test diagnostics')
    assert action(client, uid, 'resume').status_code == 409
    worker.heartbeat(uuid4())
    assert next(c for c in client.get('/health').json()['checks'] if c['name']=='Background workers')['status'] == 'ready'


def test_full_52_of_100_and_noncontiguous_resume(catalog, client):
    listing = catalog('one', 100)
    uid = start(client)
    # Exercise the actual claim, persist, checkpoint and acknowledgement for pages 1–52.
    for number in range(1, 53):
        expire_gates()
        claim = worker.claim_page(uuid4())
        assert claim.number == number
        assert worker.finish_page(claim, listing, listing.fetch(listing.plan()[number-1]))
    expire_gates()
    claim = worker.claim_page(uuid4())
    assert claim.number == 53
    assert worker.fail_page(claim, 'TIMEOUT', 'Official listing timed out.')
    report = snapshot(client)['sources'][0]
    assert (report['pages_completed'],report['pages_remaining'],report['next_page']) == (52,48,53)
    assert not report['can_retry'] and not report['can_resume']
    expire_gates()
    assert action(client, uid, 'retry_failed').status_code == 200
    next_claim = worker.claim_page(uuid4())
    assert next_claim.number == 53
    assert worker.finish_page(next_claim, listing, listing.fetch(listing.plan()[52]))
    assert worker.claim_page(uuid4()) is None  # Retry only the actual failure, never unvisited pages.
    # A historical gap below the highest checkpoint must be selected before page 54.
    with scans.transaction() as conn:
        conn.execute("""UPDATE scan_pages SET status='deferred',completed_at=NULL WHERE page_number=21""")
    assert action(client, uid, 'resume_source', 'one').status_code == 200
    expire_gates()
    claim = worker.claim_page(uuid4())
    assert claim.number == 21
    assert worker.finish_page(claim, listing, listing.fetch(listing.plan()[20]))
    expire_gates()
    assert worker.claim_page(uuid4()).number == 54
    assert all(p['attempts']==1 for p in snapshot(client)['sources'][0]['pages'][:20])


def test_atomic_rollback_and_crash_fencing(catalog, client):
    listing = catalog('one', 1)
    start(client)
    old_claim = worker.claim_page(uuid4())
    assert worker.claim_page(uuid4()) is None
    with scans.transaction() as conn:
        conn.execute("UPDATE scan_pages SET lease_until=now()-interval '1 second'")
        conn.execute("UPDATE scan_hosts SET lease_until=now()-interval '1 second'")
    new_claim = worker.claim_page(uuid4())
    fetched = listing.fetch(listing.plan()[0])
    assert not worker.finish_page(old_claim, listing, fetched)
    listing.abort_persist = True
    with pytest.raises(RuntimeError):
        worker.finish_page(new_claim, listing, fetched)
    with scans.transaction() as conn:
        assert conn.execute('SELECT count(*) FROM source_observations').fetchone() == (0,)
    listing.abort_persist = False
    assert worker.finish_page(new_claim, listing, fetched)
    assert not worker.finish_page(old_claim, listing, fetched)
    run = snapshot(client)
    assert run['status'] == 'completed' and run['pages_completed'] == 1
    assert any(e['kind'] == 'lease_expired' for e in run['events'])
    assert run['sources'][0]['pages'][0]['attempts'] == 2


def test_historical_partial_scan_resumes_only_its_missing_page(catalog, client):
    listing = catalog('one', 2)
    old = start(client)
    with scans.transaction() as conn:
        conn.execute("""UPDATE scan_pages SET status='failed',retryable=true,error_code='TIMEOUT',
            retry_at=now()-interval '1 minute',attempts=1 WHERE scan_id=%s AND page_number=1""", (old,))
        conn.execute("""UPDATE scan_pages SET status='completed',completed_at=now(),attempts=1
            WHERE scan_id=%s AND page_number=2""", (old,))
        conn.execute("UPDATE scans SET status='partial',finished_at=now() WHERE id=%s", (old,))
    newer = start(client)
    assert action(client, old, 'resume_source', 'one').status_code == 409
    with scans.transaction() as conn:
        conn.execute("UPDATE scan_pages SET status='completed',completed_at=now() WHERE scan_id=%s", (newer,))
        conn.execute("UPDATE scans SET status='completed',finished_at=now() WHERE id=%s", (newer,))
    assert action(client, old, 'resume_source', 'one').status_code == 200
    run = snapshot(client)
    assert run['id'] == str(old) and run['pages_completed'] == 1
    claim = worker.claim_page(uuid4())
    assert claim.number == 1
    assert worker.finish_page(claim, listing, listing.fetch(listing.plan()[0]))
    assert worker.claim_page(uuid4()) is None
    history = client.get(f'/scans/{old}/report').json()['scan']
    assert history['pages_completed'] == 2
    assert history['sources'][0]['pages'][1]['attempts'] == 1


@pytest.mark.parametrize('code,http,retry,eligible', [('RATE_LIMITED',429,3600,True),('CAPTCHA_REQUIRED',403,None,False),
                                                     ('PARSE_ERROR',200,None,False),('HTTP_ERROR',404,None,False)])
def test_restrictions_and_independent_sources(catalog, client, code, http, retry, eligible):
    a = catalog('aa', 2)
    catalog('bb', 1)
    a.fetch_error = FetchError(code, 'Official listing needs attention.', http_status=http, retry_after_seconds=retry)
    uid = start(client)
    assert worker.process_one(uuid4())
    if code == 'CAPTCHA_REQUIRED':
        with scans.transaction() as conn:
            conn.execute("UPDATE scan_hosts SET next_allowed=now()+interval '1 minute' WHERE host='aa.invalid'")
    assert worker.process_one(uuid4())
    assert not worker.process_one(uuid4())
    run = snapshot(client)
    assert run['status'] == ('running' if code == 'CAPTCHA_REQUIRED' else 'partial')
    assert run['pages_completed'] == 1
    assert not run['can_retry']
    assert action(client, uid, 'retry_failed').status_code == 409
    if code == 'RATE_LIMITED':
        with scans.transaction() as conn:
            assert conn.execute("SELECT retry_at >= now()+interval '59 minutes' FROM scan_pages WHERE error_code=%s", (code,)).fetchone()==(True,)
    expire_gates()
    assert snapshot(client)['can_retry'] is eligible
    if code == 'CAPTCHA_REQUIRED':
        with scans.transaction() as conn:
            assert conn.execute('SELECT count(*) FROM scan_assistance').fetchone() == (1,)
        a.fetch_error = None
        claim = worker.claim_page(uuid4())
        assert claim.source_key == 'aa' and claim.number == 2
        assert worker.finish_page(claim, a, a.fetch(a.plan()[1]))
        start(client)
        fresh = next(s for s in snapshot(client)['sources'] if s['key']=='aa')
        assert [(p['status'], p['error_code'], p['attempts']) for p in fresh['pages']] == [
            ('failed', 'CAPTCHA_REQUIRED', 0), ('pending', None, 0),
        ]
    elif eligible:
        assert action(client, uid, 'retry_source', 'aa').status_code == 200
        assert worker.claim_page(uuid4()).number == 1


def test_history_reports_and_manual_work_never_change_a_checkpoint(catalog, client):
    a = catalog('aa', 2)
    catalog('bb', 1)
    a.fetch_error = FetchError('CAPTCHA_REQUIRED', 'Official listing requires manual intervention.', http_status=403)
    uid = start(client)
    assert worker.process_one(uuid4())
    with scans.transaction() as conn:
        conn.execute("UPDATE scan_hosts SET next_allowed=now()+interval '1 minute' WHERE host='aa.invalid'")
    assert worker.process_one(uuid4())
    tasks = client.get('/assistance').json()['tasks']
    assert len(tasks) == 1
    task = tasks[0]
    assert task['scan_id']==str(uid) and task['page_number']==1 and task['session_state']=='manual_only'
    for change, status in [('defer','deferred'),('reopen','open'),('resolve','resolved')]:
        reply = client.post(f"/assistance/{task['id']}/actions", json={'action':change})
        assert reply.status_code==200 and reply.json()['tasks'][0]['status']==status
    assert client.post(f"/assistance/{task['id']}/actions",json={'action':'resolve'}).status_code==409
    report = client.get(f'/scans/{uid}/report').json()
    assert report['metrics']['unique_candidate_ids']==1 and report['metrics']['downloaded_bytes']==100
    assert report['scan']['pages_remaining']==2 and report['scan']['status']=='running'
    assert action(client,uid,'retry_failed').status_code==409
    a.fetch_error = None
    expire_gates()
    assert worker.process_one(uuid4())
    with scans.transaction() as conn:
        conn.execute("UPDATE scan_hosts SET next_allowed=now()+interval '1 minute'")
    newer = start(client)
    assert not worker.claim_page(uuid4())
    rows = client.get('/scans/history').json()['scans']
    assert [row['id'] for row in rows]==[str(newer), str(uid)]
    assert rows[1]['pages_completed']==2


def test_cleared_route_can_retry_after_the_hold_reason_changes(catalog, client):
    catalog('one', 1)
    run = start(client)
    claim = worker.claim_page(uuid4())
    assert worker.fail_page(claim, 'ACCESS_DENIED', 'The listing refused access.', http=403)
    expire_gates()
    with scans.transaction() as conn:
        conn.execute("UPDATE portal_listing_holds SET block_code='CAPTCHA_REQUIRED' WHERE host=%s", (claim.host,))
    assert not snapshot(client)['can_retry']
    with scans.transaction() as conn:
        conn.execute('UPDATE portal_listing_holds SET cleared_at=now() WHERE host=%s', (claim.host,))
        conn.execute("UPDATE scan_hosts SET block_code='ROBOTS_DISALLOWED' WHERE host=%s", (claim.host,))
    assert not snapshot(client)['can_retry']
    with scans.transaction() as conn:
        conn.execute('UPDATE scan_hosts SET block_code=NULL WHERE host=%s', (claim.host,))
    page, = snapshot(client)['sources'][0]['pages']
    assert page['error_code'] == 'ACCESS_DENIED' and page['can_retry']
    assert action(client, run, 'retry_source', 'one').is_success
    assert worker.claim_page(uuid4()).page_key == claim.page_key


def test_deep_includes_every_quick_source_only_if_work_expands(catalog, client):
    one = catalog('aa', 1)
    two = catalog('bb', 1)
    assert client.post('/scans', json={'mode':'deep'}).status_code==409
    one.plan_deep = lambda: one.plan() + [PageSpec('older', 2, 'https://aa.invalid/older')]
    response = client.post('/scans', json={'mode':'deep'})
    assert response.status_code==200, response.text
    assert response.json()['scan']['pages_total']==3
    assert client.post('/scans', json={'mode':'verify'}).status_code==409


@pytest.mark.parametrize('code,http,delay', [('RATE_LIMITED',429,3600),('ACCESS_DENIED',403,None),('CAPTCHA_REQUIRED',403,None)])
def test_cancelled_response_still_protects_portal(catalog, client, code, http, delay):
    catalog('one', 1)
    old = start(client)
    claim = worker.claim_page(uuid4())
    action(client, old, 'cancel').raise_for_status()
    start(client)  # New run is allowed but the old in-flight request still owns its host.
    assert not worker.fail_page(claim,code,'Official restriction.',http=http,retry_after=delay)
    assert worker.claim_page(uuid4()) is None
    with scans.transaction() as conn:
        gate = conn.execute("SELECT block_code,next_allowed>=now()+interval '59 minutes',lease_token FROM scan_hosts").fetchone()
        assert gate == (None, bool(delay), None)
        assert conn.execute('SELECT block_code FROM portal_listing_holds').fetchall() == ([] if delay else [(code,)])
        status = conn.execute('SELECT status,error_code FROM scan_pages WHERE scan_id=%s',(old,)).fetchone()
        assert status == ('cancelled',None)
        assert conn.execute('SELECT count(*) FROM source_observations').fetchone()==(0,)
        assert conn.execute('SELECT count(*) FROM scan_assistance').fetchone()==(int(code=='CAPTCHA_REQUIRED'),)


def test_delayed_response_cannot_overwrite_a_new_host_owner(catalog, client):
    catalog('one',1)
    run = start(client)
    abandoned = worker.claim_page(uuid4())
    action(client,run,'cancel').raise_for_status()
    start(client)
    with scans.transaction() as conn:
        conn.execute("UPDATE scan_hosts SET lease_until=now()-interval '1 second'")
    live = worker.claim_page(uuid4())
    assert not worker.fail_page(abandoned,'CAPTCHA_REQUIRED','Stale challenge.',http=403)
    with scans.transaction() as conn:
        assert conn.execute('SELECT lease_token,block_code,next_allowed FROM scan_hosts').fetchone()==(live.token,None,None)
        assert conn.execute('SELECT count(*) FROM scan_assistance').fetchone()==(0,)


def test_changed_rows_moves_and_only_needed_overlap(catalog, client):
    listing = catalog('one', 1)
    specs = [PageSpec(f'p{i}',i+1,'https://one.invalid/list'+(f'?page={i}' if i else '')) for i in range(54)]
    listing.plan = lambda: specs[:53]
    listing.plan_deep = lambda: specs
    content = {p.key:[p.key] for p in specs}
    generation = 1

    def fetch(page):
        return FetchedPage([{'id':key,'key':key,'reference':key,'date':generation if key=='changed' else 0}
                            for key in content[page.key]],30, 'session-dependent-body')
    listing.fetch = fetch

    def complete():
        while True:
            expire_gates()
            if not worker.process_one(uuid4()):
                break

    content['p0'] = ['stationary','changed','moved']
    content['p1'] = ['old']
    content['p52'] = ['boundary','lost']
    first = start(client)
    complete()
    assert snapshot(client)['sources'][0]['reconciliation_pages']==[]
    generation = 2
    content['p0'] = ['changed','stationary']
    content['p1'] = ['moved','old']
    content['p52'] = ['boundary','new']
    second = start(client)
    complete()
    source = snapshot(client)['sources'][0]
    assert source['can_reconcile'] and source['pages_completed']==53
    assert [p['number'] for p in source['reconciliation_pages']]==[1,2,53,54]
    assert source['moved_references']==[{'key':'moved','reference':'moved','from_page':1,'to_page':2}]
    assert source['pages'][0]['drift']['changed'][0]['key']=='changed'
    assert source['pages'][0]['drift']['previous_scan_id']==str(first)
    assert len(source['pages'][0]['drift']['reordered'])==2
    followup = action(client, second, 'reconcile_source','one')
    assert followup.status_code==200, followup.text
    targeted = followup.json()['scan']
    assert targeted['mode']=='reconcile' and targeted['reconciles_scan_id']==str(second)
    assert [p['number'] for p in targeted['sources'][0]['pages']]==[1,2,53,54]
    complete()
    assert snapshot(client)['pages_completed']==4 and not snapshot(client)['sources'][0]['can_reconcile']
    old = client.get(f'/scans/{second}/report').json()['scan']
    assert old['pages_completed']==53 and all(p['attempts']==1 for p in old['sources'][0]['pages'])


def test_verify_dispatch_only_uses_verification_persistence(catalog, client):
    listing = catalog('one',1)
    calls = []
    listing.plan_verify = lambda conn: listing.plan()
    listing.fetch = lambda page: FetchedPage([{'key':'notice'}],20,'hash',page)
    listing.persist_verify = lambda conn,page: (calls.append('verified') or PersistedPage(0,0,[]))
    listing.persist = lambda *_:pytest.fail('Discovery persistence was called for a verify job')
    reply = client.post('/scans',json={'mode':'verify'})
    assert reply.status_code==200 and reply.json()['scan']['pages_total']==1
    assert worker.process_one(uuid4())
    assert calls==['verified'] and snapshot(client)['status']=='completed'
    with scans.transaction() as conn:
        assert conn.execute('SELECT listing_members,drift FROM scan_pages').fetchone()==(None,None)


def test_reconcile_distinct_sources_from_one_completed_parent(catalog, client):
    first_source = catalog('aa', 1)
    other_source = catalog('bb', 1)
    generation = 0
    def fetch(page):
        return FetchedPage([{'key':'same-record','id':'same-record','reference':'same-reference','value':generation}],
                           10,'digest',page)
    first_source.fetch = other_source.fetch = fetch
    def finish_run():
        while True:
            expire_gates()
            if not worker.process_one(uuid4()):
                break
    start(client)
    finish_run()
    changed = start(client)
    generation = 1
    finish_run()
    assert all(s['can_reconcile'] for s in snapshot(client)['sources'])
    action(client,changed,'reconcile_source','aa').raise_for_status()
    assert action(client,changed,'reconcile_source','bb').status_code==409  # Concurrent runs are fenced.
    finish_run()
    parent = client.get(f'/scans/{changed}/report').json()['scan']
    allowed = {s['key']:s['can_reconcile'] for s in parent['sources']}
    assert allowed == {'aa':False,'bb':True}
    action(client,changed,'reconcile_source','bb').raise_for_status()
    finish_run()
    start(client)
    assert action(client,changed,'reconcile_source','bb').status_code==409


def test_duplicate_reference_evidence_is_scoped_to_the_same_listing(catalog, client):
    listing = catalog('one',1)
    specs = [PageSpec('a',1,'https://one.invalid/gem'),PageSpec('b',2,'https://one.invalid/gem?page=1'),
             PageSpec('q',3,'https://one.invalid/niq')]
    listing.plan = lambda:specs
    content = {'a':['original'],'b':['other'],'q':['other']}
    listing.fetch = lambda page:FetchedPage([{'key':key,'id':key,'reference':key} for key in content[page.key]], 2,'digest',page)
    def complete():
        for _ in specs:
            expire_gates()
            assert worker.process_one(uuid4())
    start(client)
    complete()
    assert snapshot(client)['sources'][0]['duplicate_references'] == []
    content['a'].append('other')
    start(client)
    complete()
    source = snapshot(client)['sources'][0]
    assert source['duplicate_references']==[{'key':'other','reference':'other','pages':[1,2],'occurrences':2}]
    assert [p['number'] for p in source['reconciliation_pages']]==[1,2]
    assert source['moved_references']==[]


def test_real_bilaspur_verify_mode_rechecks_only_saved_candidate_mirror(test_schema, client, monkeypatch):
    from critical_app.adapters import ADAPTERS, listings
    from tests.test_adapters import BILASPUR_HTML

    migrate()
    adapter = ADAPTERS['aiims-bilaspur']
    page = adapter.plan()[0]
    body = BILASPUR_HTML
    requests = []
    def fixture_response(url, **kwargs):
        requests.append(url)
        assert url == page.url
        return body.encode()
    monkeypatch.setattr(listings,'check_robots',lambda *_:None)
    monkeypatch.setattr(listings,'public_get',fixture_response)
    with scans.transaction() as conn:
        conn.execute('INSERT INTO sources(key,name,url) VALUES(%s,%s,%s)',('aiims-bilaspur','Bilaspur fixture',page.url))
        assert adapter.plan_verify(conn)==[]
        adapter.persist(conn,adapter.fetch(page))
    for change,status in ((lambda html: html,'unchanged'),
                          (lambda html: html.replace('06-11-2026','12-11-2026'),'changed'),
                          (lambda html: html.replace('GEM/2026/B/1234','GEM/2026/B/4321'),'not_on_page')):
        body = change(body)
        expire_gates()
        run = client.post('/scans',json={'mode':'verify'})
        assert run.status_code==200 and run.json()['scan']['pages_total']==1
        assert worker.process_one(uuid4())
        assert snapshot(client)['status']=='completed'
        with scans.transaction() as conn:
            assert conn.execute('SELECT status FROM listing_verification_checks ORDER BY id DESC LIMIT 1').fetchone()==(status,)
            assert conn.execute('SELECT review_state,deadline_verified,procurement_status FROM tenders').fetchall()==[('review',False,'unknown')]
            assert conn.execute('SELECT count(*) FROM scan_pages WHERE listing_members IS NOT NULL').fetchone()==(0,)
    assert requests == [page.url]*4


def test_gem_shared_endpoint_preserves_each_equipment_query(catalog, client):
    listing = catalog('gem',1)
    url = 'https://gem.invalid/all-bids'
    ventilators = PageSpec('gem-ventilator',1,url)
    pumps = PageSpec('gem-infusion-pump',2,url)
    listing.plan = lambda:[ventilators,pumps]
    content = {ventilators.key:['common','first'], pumps.key:['common','second']}
    listing.fetch = lambda page:FetchedPage([{'key':key,'id':key,'reference':key} for key in content[page.key]],2,'hash',page)
    def complete():
        for _ in range(2):
            expire_gates()
            assert worker.process_one(uuid4())
    start(client)
    complete()
    assert snapshot(client)['sources'][0]['duplicate_references']==[]
    # A common bid starts appearing in the pump search after leaving the ventilator search.
    # This is a search-membership change; there was no movement between listing pages.
    content[ventilators.key] = ['common']
    content[pumps.key] = ['common','second','first']
    start(client)
    complete()
    source = snapshot(client)['sources'][0]
    assert source['duplicate_references']==[] and source['moved_references']==[]
    assert source['pages'][0]['drift']['absent'][0]['key']=='first'
    assert source['pages'][1]['drift']['added'][0]['key']=='first'
    content[ventilators.key].append('second')
    start(client)
    complete()
    assert [p['key'] for p in snapshot(client)['sources'][0]['reconciliation_pages']]==[ventilators.key]


def test_source_rescan_has_a_fresh_bounded_plan_and_preserves_completed_run(catalog, client):
    catalog('aa',2)
    catalog('bb',1)
    original = start(client)
    assert action(client,original,'rescan_source','aa').status_code==409
    for _ in range(3):
        expire_gates()
        assert worker.process_one(uuid4())
    expire_gates()
    sources = {s['key']:s for s in snapshot(client)['sources']}
    assert sources['aa']['can_rescan'] and sources['aa']['rescan_pages']==2
    response = action(client,original,'rescan_source','aa')
    assert response.status_code==200,response.text
    fresh = response.json()['scan']
    assert fresh['id']!=str(original) and fresh['mode']=='quick' and fresh['pages_total']==2
    assert fresh['pages_completed']==0 and all(e['source_key'] in (None,'aa') for e in fresh['events'])
    assert client.get(f'/scans/{original}/report').json()['scan']['pages_completed']==3


def test_scheduled_slot_is_opt_in_atomic_and_waits_for_active_runs(catalog, client):
    from critical_app.scan_schedule import enqueue_due_scan
    catalog('one',1)
    settings = client.get('/scans/schedule').json()
    assert settings['frequency']=='off' and settings['next_due_at'] is None
    assert settings['timezone']=='Asia/Kolkata' and settings['last_enqueued_at'] is None
    assert enqueue_due_scan() is None and snapshot(client) is None
    payload = {'frequency':'daily','mode':'quick','local_time':'09:30','weekday':2}
    assert client.put('/scans/schedule',json={**payload,'local_time':'25:00'}).status_code==422
    assert client.put('/scans/schedule',json=payload,headers={'Origin':'https://foreign.invalid'}).status_code==403
    assert client.put('/scans/schedule',json={**payload,'mode':'deep'}).status_code==409
    response = client.put('/scans/schedule',json=payload)
    assert response.status_code==200, response.text
    assert response.json()['next_due_at'] is not None and enqueue_due_scan() is None
    first = start(client)
    with scans.transaction() as conn:
        conn.execute("UPDATE local_scan_schedule SET next_due_at=now()-interval '9 days'")
    overdue = client.get('/scans/schedule').json()['next_due_at']
    assert client.put('/scans/schedule',json=payload).json()['next_due_at']==overdue
    assert enqueue_due_scan() is None
    assert client.get('/scans/schedule').json()['last_enqueued_at'] is None
    action(client,first,'cancel').raise_for_status()
    with ThreadPoolExecutor(max_workers=3) as pool:
        results = list(pool.map(lambda _:enqueue_due_scan(),range(3)))
    assert sum(result is not None for result in results)==1
    scheduled = snapshot(client)
    assert scheduled['status']=='queued' and scheduled['mode']=='quick' and any(e['kind']=='scheduled_scan' for e in scheduled['events'])
    assert len(client.get('/scans/history').json()['scans'])==2
    with scans.transaction() as conn:
        assert conn.execute('SELECT last_enqueued_at IS NOT NULL AND next_due_at>clock_timestamp() FROM local_scan_schedule').fetchone()==(True,)
    action(client,scheduled['id'],'cancel').raise_for_status()
    assert enqueue_due_scan() is None
    assert client.put('/scans/schedule',json={**payload,'frequency':'off'}).json()['next_due_at'] is None
    assert enqueue_due_scan() is None


def test_weekly_local_slot_and_scheduled_deep_plan(catalog, client):
    from datetime import datetime,time,timedelta
    from critical_app.scan_schedule import enqueue_due_scan,next_due,SCHEDULE_ZONE
    monday = datetime(2026,11,23,9,0,tzinfo=SCHEDULE_ZONE)
    assert next_due('daily',time(9),0,monday)==monday+timedelta(days=1)
    assert next_due('weekly',time(9),0,monday)==monday+timedelta(days=7)
    assert next_due('weekly',time(8,30),1,monday)==datetime(2026,11,24,8,30,tzinfo=SCHEDULE_ZONE)
    listing = catalog('one',1)
    listing.plan_deep = lambda:listing.plan()+[PageSpec('archive',2,'https://one.invalid/older')]
    payload = {'frequency':'weekly','mode':'deep','local_time':'18:10','weekday':5}
    assert client.put('/scans/schedule',json=payload).status_code==200
    with scans.transaction() as conn:
        conn.execute("UPDATE local_scan_schedule SET next_due_at=now()-interval '2 weeks'")
    assert enqueue_due_scan() is not None
    scan = snapshot(client)
    assert scan['mode']=='deep' and scan['pages_total']==2


def test_permanent_page_error_does_not_strand_a_healthy_unvisited_page(catalog, client):
    listing = catalog('one', 3)
    uid = start(client)
    claim = worker.claim_page(uuid4())
    assert claim.number == 1
    assert worker.finish_page(claim, listing, listing.fetch(listing.plan()[0]))
    expire_gates()
    claim = worker.claim_page(uuid4())
    assert claim.number == 2
    assert worker.fail_page(claim, 'HTTP_ERROR', 'Official query returned HTTP 404.', http=404)
    with scans.transaction() as conn:
        assert conn.execute("""
            SELECT h.next_allowed >= p.last_attempt + interval '2 seconds'
            FROM scan_pages p JOIN scan_hosts h USING(host) WHERE p.scan_id=%s AND p.page_number=2
        """, (uid,)).fetchone() == (True,)
        # Extend the cooldown so a slow test host cannot accidentally skip the blocked state.
        conn.execute("UPDATE scan_hosts SET next_allowed=now()+interval '1 minute' WHERE host=%s", (claim.host,))
    source = snapshot(client)['sources'][0]
    assert not source['can_retry'] and source['can_resume']
    assert action(client, uid, 'resume_source', 'one').status_code == 200
    assert worker.claim_page(uuid4()) is None
    expire_gates()
    next_claim = worker.claim_page(uuid4())
    assert next_claim.number == 3
    assert worker.finish_page(next_claim, listing, listing.fetch(listing.plan()[2]))
    assert [page['status'] for page in snapshot(client)['sources'][0]['pages']] == ['completed','failed','completed']


def test_deep_discovery_adds_only_authorized_pages_to_the_same_checkpointed_run(catalog, client):
    listing = catalog('dynamic', 3)
    first, second, third = listing.plan()
    listing.plan_deep = lambda: [first]
    listing.deep_replaces_quick = True
    listing.accepts_page = lambda page: page in listing.plan()
    response = client.post('/scans', json={'mode':'deep'})
    assert response.status_code == 200, response.text
    uid = UUID(response.json()['scan']['id'])
    assert response.json()['scan']['pages_total'] == 1
    claim = worker.claim_page(uuid4())
    fetched = FetchedPage([{'id':first.key}], 100, 'first', first, (second, third), 27, 'Three accessible pages')
    assert worker.finish_page(claim, listing, fetched)
    current = snapshot(client)
    assert current['id'] == str(uid)
    assert current['pages_total'] == 3 and current['pages_completed'] == 1
    assert current['sources'][0]['pages'][0]['reported_results'] == 27
    expire_gates()
    claim = worker.claim_page(uuid4())
    fake = PageSpec("four", 4, "https://unauthorized.invalid/")
    with pytest.raises(ValueError, match="Additional page"):
        worker.finish_page(claim, listing, FetchedPage([{'id':second.key}], 100, 'second', second, (fake,)))
    assert snapshot(client)['pages_completed'] == 1
    assert worker.finish_page(claim, listing, FetchedPage([{'id':second.key}], 100, 'second', second, (third,)))
    assert snapshot(client)['pages_total'] == 3


def test_bounded_distinct_host_leases_and_cooldown(catalog, client, monkeypatch):
    """Exercise the real DB gates, with local fixture adapters only."""
    from critical_app import database

    monkeypatch.setattr(database, "MAX_CONCURRENT_HOSTS", 2)
    listings = {key: catalog(key, 2) for key in ("aa", "bb", "cc")}
    start(client)
    first = worker.claim_page(uuid4())
    second = worker.claim_page(uuid4())
    assert first and second and first.host != second.host
    assert worker.claim_page(uuid4()) is None
    assert worker.finish_page(first, listings[first.source_key], listings[first.source_key].fetch(
        listings[first.source_key].plan()[first.number - 1]))
    with scans.transaction() as conn:
        assert conn.execute("""
            SELECT h.next_allowed >= p.last_attempt + interval '2 seconds'
            FROM scan_pages p JOIN scan_hosts h USING(host)
            WHERE p.scan_id=%s AND p.source_key=%s AND p.page_key=%s
        """, (first.scan_id, first.source_key, first.page_key)).fetchone() == (True,)
        conn.execute("UPDATE scan_hosts SET next_allowed=now()+interval '1 minute' WHERE host=%s", (first.host,))
    third = worker.claim_page(uuid4())
    assert third and third.host not in {first.host, second.host}
    with scans.transaction() as conn:
        assert conn.execute("SELECT count(*) FROM scan_hosts WHERE lease_until>clock_timestamp()").fetchone() == (2,)
        assert conn.execute("SELECT next_allowed>clock_timestamp() FROM scan_hosts WHERE host=%s", (first.host,)).fetchone() == (True,)


def test_host_renewal_fences_admission_across_database_connections(catalog, client):
    from critical_app import database

    catalog('one', 1)
    start(client)
    # An admission cannot count a lease as free during an uncommitted renewal.
    # Use independently checked-out PostgreSQL connections for both clients.
    with scans.transaction() as renewing:
        database.lock_host_renewals(renewing)
        with database.database_engine().begin() as verifier:
            assert not database.host_slot_available(verifier)
        assert worker.claim_page(uuid4()) is None
        assert renewing.execute("SELECT status,attempts FROM scan_pages").fetchone() == ('pending', 0)
    with database.database_engine().begin() as verifier:
        assert database.host_slot_available(verifier)
        assert worker.claim_page(uuid4()) is None
    assert worker.claim_page(uuid4()).attempts == 1


def test_renew_only_the_matching_live_page_and_host(catalog, client):
    listing = catalog('hll', 1)
    listing.plan = lambda: [HLL_PAGES[0]]
    start(client)
    owner = uuid4()
    claim = worker.claim_page(owner)
    detail = HLL_PAGES[0].url + '/view/reference/' + 'c' * 32 + 'hYMain01'

    def leases():
        with scans.transaction() as conn:
            return conn.execute("""
                SELECT p.lease_token,h.lease_token,p.lease_until,h.lease_until
                FROM scan_pages p JOIN scan_hosts h USING(host)
            """).fetchone()

    initial = leases()
    assert initial[:2] == (claim.token, claim.token) and initial[2] == initial[3]
    worker.renew_claims(uuid4(), [claim.token])
    worker.renew_claims(owner, [uuid4()])
    assert leases() == initial
    with scans.transaction() as locked:
        locked.execute('SELECT host FROM scan_hosts FOR UPDATE')
        worker.renew_claims(owner, [claim.token])
        assert leases() == initial
    worker.renew_claims(owner, [claim.token])
    renewed = leases()
    assert renewed[:2] == initial[:2] and renewed[2] == renewed[3] > initial[2]
    assert worker.authorize_hll_detail(claim, detail) is None
    extended = leases()
    assert extended[:2] == initial[:2] and extended[2] == extended[3] > renewed[2]

    with scans.transaction() as conn:
        conn.execute("UPDATE scan_hosts SET lease_until=now()-interval '1 second'")
    expired = leases()
    worker.renew_claims(owner, [claim.token])
    with pytest.raises(FetchError) as lost:
        worker.authorize_hll_detail(claim, detail)
    assert lost.value.error_code == 'LEASE_EXPIRED' and leases() == expired
    with scans.transaction() as conn:
        conn.execute("UPDATE scan_pages SET lease_until=now()-interval '1 second'")
    replacement = worker.claim_page(owner)
    assert replacement.token != claim.token and replacement.attempts == 2
    current = leases()
    worker.renew_claims(owner, [claim.token])
    assert not worker.fail_page(claim, 'ACCESS_DENIED', 'Late refusal.', http=403)
    assert leases() == current
    with scans.transaction() as conn:
        assert conn.execute("SELECT count(*) FROM portal_listing_holds").fetchone() == (0,)


def test_expired_claim_attempt_limit_requires_manual_retry(catalog, client):
    catalog('one', 1)
    run = start(client)
    for attempt in range(1, 4):
        claim = worker.claim_page(uuid4())
        assert claim and claim.attempts == attempt
        with scans.transaction() as conn:
            conn.execute("UPDATE scan_pages SET lease_until=now()-interval '1 second'")
            conn.execute("UPDATE scan_hosts SET lease_until=now()-interval '1 second'")
    assert worker.claim_page(uuid4()) is None
    latest = snapshot(client)
    assert latest['status'] == 'failed' and latest['can_retry']
    assert latest['sources'][0]['pages'][0]['error_code'] == 'LEASE_EXPIRED'
    assert worker.claim_page(uuid4()) is None
    assert action(client, run, 'retry_failed').is_success
    assert worker.claim_page(uuid4()).attempts == 4


def test_due_transient_retry_is_bounded_and_preserves_unvisited_checkpoints(catalog, client):
    catalog("one", 2)
    uid = start(client)
    first = worker.claim_page(uuid4())
    assert first and first.number == 1
    for attempt in range(1, 4):
        assert first.attempts == attempt
        assert worker.fail_page(first, "TIMEOUT", "Fixture connection timed out.")
        assert worker.claim_page(uuid4()) is None
        expire_gates()
        first = worker.claim_page(uuid4())
        if attempt < 3:
            assert first and first.number == 1
        else:
            assert first is None
    view = snapshot(client)
    assert view["id"] == str(uid)
    assert view["sources"][0]["pages"][0]["attempts"] == 3
    assert view["sources"][0]["pages"][1]["status"] == "deferred"
    assert sum(event["kind"] == "automatic_retry" for event in view["events"]) == 2


def test_assisted_observation_does_not_supersede_settled_retry(catalog, client):
    catalog("one", 1)
    original = start(client)
    failed = worker.claim_page(uuid4())
    assert failed and worker.fail_page(failed, "TIMEOUT", "Fixture timed out.")
    with scans.transaction() as conn:
        assisted = conn.execute("""
            INSERT INTO scans(mode,status,finished_at)
            VALUES('quick','completed',clock_timestamp()) RETURNING id
        """).fetchone()[0]
        scans.event(conn, assisted, scans.ASSISTED_SCAN_MARKER, "Completed human capture.")
    expire_gates()
    retry = worker.claim_page(uuid4())
    assert retry and retry.scan_id == original and retry.attempts == 2
