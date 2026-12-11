from sqlalchemy import text

from critical_app.database import database_engine
from tests.test_foundation import client, migrate, test_schema  # noqa: F401


def test_insights_distinguishes_originals_checks_and_distinct_tenders(test_schema, client):
    migrate()
    with database_engine().begin() as conn:
        conn.exec_driver_sql("INSERT INTO sources(key,name,url) VALUES ('gem','GeM','https://bidplus.gem.gov.in/all-bids')")
        conn.exec_driver_sql("""
            INSERT INTO sources(key,name,url) VALUES ('aiims-jammu','AIIMS Jammu','https://aiimsjammu.edu.in');
            INSERT INTO tenders(official_id,title,source_key,url,identity_namespace,deadline_date)
            VALUES ('JAMMU/HOLD/1','Disabled source','aiims-jammu','https://aiimsjammu.edu.in/tender','jammu:fixture',NULL),
                   ('GEM/2026/B/2','Historical notice','gem','https://bidplus.gem.gov.in/showbidDocument/2','gem:fixture',now()::date-30),
                   ('GEM/2026/B/3','Candidate without documents','gem','https://bidplus.gem.gov.in/showbidDocument/3','gem:fixture',NULL)
        """)
        tender = conn.exec_driver_sql("""INSERT INTO tenders(official_id,title,source_key,url,identity_namespace,buyer)
            VALUES('GEM/2026/B/1','Syringe pump','gem','https://bidplus.gem.gov.in/showbidDocument/1','gem:fixture','Test Buyer')
            RETURNING id""").scalar_one()
        job = conn.execute(text("""INSERT INTO verification_jobs(tender_id,action,state,finished_at)
            VALUES(:tender,'verify','partial',now()) RETURNING id"""), {"tender": tender}).scalar_one()
        conn.execute(text("""INSERT INTO verification_steps(job_id,kind,url,state,finished_at) VALUES
            (:job,'document','https://bidplus.gem.gov.in/showbidDocument/1','complete',now()),
            (:job,'related','https://bidplus.gem.gov.in/showbidDocument/2','blocked',now())"""), {"job": job})
        conn.execute(text("""INSERT INTO document_files(digest,kind,bytes,findings)
            VALUES(:digest,'pdf',40,'{}')"""), {"digest": "d" * 64})
        conn.execute(text("""INSERT INTO tender_documents(tender_id,digest,filename,source_url,provenance) VALUES
            (:tender,:digest,'original.pdf','https://bidplus.gem.gov.in/showbidDocument/1','official_retrieval'),
            (:tender,:digest,'mirror.pdf','https://aiimsbilaspur.edu.in/sites/default/files/mirror.pdf','official_retrieval')"""),
            {"tender": tender, "digest": "d" * 64})
        conn.execute(text("""INSERT INTO verification_evidence(job_id,tender_id,field,value,location,excerpt,source_url,parser_version)
            SELECT :job,:tender,field,'2026-11-28','page 1','observed','https://bidplus.gem.gov.in/all-bids','test'
            FROM unnest(ARRAY['effective_amendment_date','effective_amendment_date','deadline_extended']) AS n(field)"""),
            {"job": job, "tender": tender})

    response = client.get('/insights?days=7')
    assert response.status_code == 200, response.text
    result = response.json()
    overview = client.get('/overview').json()
    buckets = overview['buckets']
    assert buckets['external_blocked'] == buckets['historical_unverified'] == 1
    assert sum(overview['disposition_counts'].values()) == buckets['discovered'] == 4
    for tender in overview['tenders']:
        assert set(tender['buckets']).intersection(overview['disposition_counts']) == {tender['primary_disposition']}
    assert result['verification']['awaiting'] == buckets['awaiting_verification']
    assert result['verification'] == {'awaiting': 1, 'without_documents': 1, 'queued_or_running': 0, 'needs_attention': 0}
    assert result['document_activity'] == {
        'official_originals': 1, 'completed_document_checks': 1, 'document_checks_needing_attention': 1,
        'recorded_amendments': 1, 'recorded_extensions': 1,
    }
    assert result['buyers'] == [{'buyer': 'Test Buyer', 'newly_discovered': 1}]
    assert client.get('/insights?days=31').status_code == 422
    history = client.get('/insights?days=365').json()['weekly_activity']
    assert len(history) == 1
    assert history[0]['official_original_bytes'] == 40 and history[0]['jobs_finished'] == 1
    assert history[0]['jobs_complete'] == 0 and history[0]['original_checks_complete'] == 1
