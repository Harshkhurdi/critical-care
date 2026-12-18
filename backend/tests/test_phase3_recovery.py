import json
from dataclasses import asdict
from hashlib import sha256

import pytest
from sqlalchemy import text

from critical_app import auto_verify
from critical_app.database import database_engine
from critical_app.delivery_geography import classify_delivery
from critical_app.documents import document_path
from tests.test_auto_verify import GEM, REF, pdf, run_to_finish, seed
from tests.test_foundation import client, migrate, test_schema  # noqa: F401


def test_retry_only_schedules_unfinished_transient_stages(test_schema, client, monkeypatch):
    migrate()
    tender = seed('gem', GEM)
    with database_engine().begin() as conn:
        conn.execute(text("""UPDATE tenders SET review_state='confirmed',deadline='2099-12-31T17:00:00+05:30',
            deadline_date='2099-12-31',deadline_verified=true WHERE id=:tender"""), {"tender": tender})
        conn.execute(text("""INSERT INTO tender_regions(tender_id,region_key,evidence,evidence_url)
            VALUES (:tender,'punjab','Official address',:url)"""), {"tender": tender, "url": GEM})
        conn.execute(text("""INSERT INTO tender_items(tender_id,item_key,description,category_key,classification,evidence,evidence_url)
            VALUES (:tender,'pump','Syringe pump','INFUSION_PUMPS','confirmed','Page 1',:url)"""), {"tender": tender,"url": GEM})
        job_id = conn.execute(text("""INSERT INTO verification_jobs(tender_id,action,state,finished_at)
            VALUES(:tender,'verify','partial',now()) RETURNING id"""), {"tender": tender}).scalar_one()
        conn.execute(text("""INSERT INTO verification_steps(job_id,kind,url,state,code) VALUES
            (:job,'document',:url,'complete',NULL),
            (:job,'related','https://bidplus.gem.gov.in/showbidDocument/456','partial','AMENDMENT_REVIEW'),
            (:job,'gem_status',:listing,'failed','TIMEOUT')"""),
            {"job": job_id, "url": GEM, "listing": auto_verify.gem.LISTING})
    result = client.post('/verification/jobs', json={'action': 'resume_incomplete', 'tender_id': str(tender)})
    assert result.json() == {'eligible': 1, 'queued': 1}
    with database_engine().connect() as conn:
        jobs = conn.exec_driver_sql("""SELECT j.initialized,s.kind,s.state
            FROM verification_jobs j JOIN verification_steps s ON s.job_id=j.id WHERE j.action='resume_incomplete'""").all()
        assert jobs == [(True, 'gem_status', 'queued')]
    assert client.post('/verification/jobs', json={'action': 'retry_failures'}).json()['queued'] == 0
    monkeypatch.setattr(auto_verify, 'fetch_listing', lambda *_: ([{
        'reference': REF, 'source_end_timestamp': '2099-12-31T17:00:00Z',
        'gem_amendment': {'state': 'none', 'url': auto_verify.gem.LISTING, 'digest': 'b' * 64},
    }], 'a' * 64))
    run_to_finish(tender)
    with database_engine().connect() as conn:
        assert conn.exec_driver_sql('SELECT count(*) FROM active_tenders').scalar_one() == 0
        assert conn.exec_driver_sql('SELECT procurement_status FROM tenders').scalar_one() == 'unknown'


def test_protected_original_replay_never_performs_public_requests(test_schema, client, monkeypatch, tmp_path):
    migrate()
    monkeypatch.setenv('CRITICALCARE_RUNTIME_DIR', str(tmp_path))
    tender = seed('gem', GEM)
    body = pdf(["Bid Number: " + REF, "Item Category: Syringe Pump", "Delivery Address: Hospital, Chandigarh",
                "Buyer Name: Test buyer", "Closing Date: 31-12-2099 17:00:00"])
    digest = sha256(body).hexdigest()
    path = document_path(digest)
    path.parent.mkdir(parents=True)
    path.write_bytes(body)
    with database_engine().begin() as conn:
        conn.execute(text("""INSERT INTO document_files(digest,kind,bytes,findings)
            VALUES (:hash,'pdf',:length,CAST(:findings AS jsonb))"""),
            {"hash": digest, "length": len(body), "findings": json.dumps({'parser_version': 'old', 'items': [], 'notes': []})})
        conn.execute(text("""INSERT INTO tender_documents(tender_id,digest,filename,source_url,provenance)
            VALUES (:tender,:hash,'saved.pdf',:url,'official_retrieval')"""), {"tender": tender, "hash": digest, "url": GEM})

    def unexpected_request(*args):
        raise AssertionError('Replay initiated a request')

    monkeypatch.setattr(auto_verify, 'retrieve_document', unexpected_request)
    monkeypatch.setattr(auto_verify, 'fetch_listing', unexpected_request)
    result = client.post('/verification/jobs', json={'action': 'reprocess_saved'})
    assert result.json() == {'eligible': 1, 'queued': 1}
    run_to_finish(tender)
    assert path.read_bytes() == body
    result = client.get('/verification/gaps').json()
    row = next(row for row in result['candidates'] if row['key'] == str(tender))
    assert row['buyer_verified'] and row['consignee_verified'] and row['exact_future_deadline']
    assert row['regions'] == ['chandigarh'] and not row['verified_active']
    assert client.post('/verification/jobs', json={'action': 'reprocess_saved'}).json()['queued'] == 0


def test_new_review_can_replay_an_already_parsed_original_once(test_schema, client, monkeypatch, tmp_path):
    from dataclasses import replace
    from critical_app import reviewed_originals

    migrate()
    monkeypatch.setenv('CRITICALCARE_RUNTIME_DIR', str(tmp_path))
    tender = seed('gem', GEM)
    body = pdf(["Bid Number: " + REF])
    digest = sha256(body).hexdigest()
    path = document_path(digest)
    path.parent.mkdir(parents=True)
    path.write_bytes(body)
    example = next(record for record in reviewed_originals.REVIEWED_ORIGINALS.values() if record.source == 'gem')
    record = replace(example, digest=digest, listing_id=REF, reference=REF, url=GEM)
    monkeypatch.setitem(reviewed_originals.REVIEWED_ORIGINALS, digest, record)
    parameters = {"id": tender, "digest": digest, "bytes": len(body), "url": GEM,
                  "version": auto_verify.PARSER_VERSION}
    monkeypatch.setitem(auto_verify.REVIEWED_REPLAY_PARAMS, "reviewed_records", json.dumps([{
        "digest": digest, "url": GEM, "source": "gem", "listing": REF, "reference": REF, "note": record.scope_note,
    }]))
    with database_engine().begin() as conn:
        conn.execute(text("""
            INSERT INTO document_files(digest,kind,bytes,findings)
            VALUES (:digest,'pdf',:bytes,jsonb_build_object('parser_version',CAST(:version AS text),'notes','[]'::jsonb))
        """), parameters)
        conn.execute(text("""
            INSERT INTO tender_documents(tender_id,digest,filename,source_url,provenance)
            VALUES (:id,:digest,'saved.pdf',:url,'official_retrieval')
        """), parameters)
        conn.execute(text("""
            WITH previous AS (
                INSERT INTO verification_jobs(tender_id,action,state) VALUES (:id,'reprocess_saved','partial') RETURNING id
            )
            INSERT INTO verification_steps(job_id,kind,url,state,digest,detail)
            SELECT id,'document',:url,'partial',:digest,'Saved document replay ' || :version || '. Old extraction.'
            FROM previous
        """), parameters)

    def unexpected_work(*args, **kwargs):
        pytest.fail('The reviewed original should reuse protected bytes and saved extraction.')

    monkeypatch.setattr(auto_verify, 'retrieve_document', unexpected_work)
    monkeypatch.setattr(auto_verify, 'extract_document', unexpected_work)
    response = client.post('/verification/jobs', json={'action': 'reprocess_saved', 'tender_id': str(tender)})
    assert response.json() == {'eligible': 1, 'queued': 1}
    run_to_finish(tender)
    with database_engine().connect() as conn:
        assert conn.scalar(text("SELECT excerpt FROM verification_evidence WHERE field='purchase_scope_review'")) == record.scope_note
    assert client.post('/verification/jobs', json={'action': 'reprocess_saved'}).json()['queued'] == 0


def test_comprehensive_start_persists_official_regional_plan(test_schema, client):
    migrate()
    with database_engine().begin() as conn:
        conn.exec_driver_sql("INSERT INTO sources (key,name,url) VALUES ('gem','GeM','https://bidplus.gem.gov.in/all-bids')")
    result = client.post('/scans', json={'mode': 'comprehensive'})
    assert result.is_success, result.text
    scan = result.json()['scan']
    assert scan['mode'] == 'comprehensive'
    assert scan['pages_total'] > 20
    assert all(page['key'].startswith('deep:regional-') for page in scan['sources'][0]['pages'])


def test_saved_delivery_columns_supersede_false_automatic_geography(test_schema, client, monkeypatch, tmp_path):
    migrate()
    monkeypatch.setenv('CRITICALCARE_RUNTIME_DIR', str(tmp_path))
    tender = seed('gem', GEM)
    body = pdf(["Bid Number: " + REF])
    digest = sha256(body).hexdigest()
    path = document_path(digest)
    path.parent.mkdir(parents=True)
    path.write_bytes(body)
    with database_engine().begin() as conn:
        conn.execute(text("""INSERT INTO document_files(digest,kind,bytes,findings) VALUES (:digest,'pdf',:bytes,'{}');"""),
                     {"digest": digest, "bytes": len(body)})
        conn.execute(text("""INSERT INTO tender_documents(tender_id,digest,filename,source_url,provenance)
            VALUES (:tender,:digest,'saved.pdf',:url,'official_retrieval')"""), {"tender": tender, "digest": digest, "url": GEM})
        conn.execute(text("""INSERT INTO tender_regions(tender_id,region_key,evidence,evidence_url,automatically_verified)
            VALUES (:tender,'chandigarh','Previous extraction',:url,true)"""), {"tender": tender, "url": GEM})

    monkeypatch.setattr(auto_verify, 'extract_document', lambda *args, **kwargs: {
        'fields': {'bid_reference': {'value': REF, 'location': 'Page 1'}}, 'notes': [], 'items': [],
        'parser_version': auto_verify.PARSER_VERSION, 'destinations': [
            {'address': 'Central Stores, Chandigarh', 'location': 'Page 2',
             'geography': asdict(classify_delivery('Central Stores, Chandigarh, Punjab'))},
            {'address': 'District Hospital, Central Stores', 'location': 'Page 3',
             'geography': asdict(classify_delivery('District Hospital, Central Stores, Punjab'))},
        ],
    })
    assert client.post('/verification/jobs', json={'action': 'reprocess_saved'}).json()['queued'] == 1
    run_to_finish(tender)
    with database_engine().connect() as conn:
        assert conn.exec_driver_sql('SELECT region_key FROM current_tender_regions').scalar_one() == 'punjab'
        assert conn.exec_driver_sql("SELECT superseded_at IS NOT NULL FROM tender_regions WHERE region_key='chandigarh'").scalar_one()
