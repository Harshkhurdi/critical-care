from sqlalchemy import text

from critical_app.auto_verify import JOB_STAGE_LIMIT
from critical_app.database import database_engine
from tests.test_foundation import client, migrate, test_schema


def test_job_history_returns_bounded_safe_stage_progress(test_schema, client):
    migrate()
    with database_engine().begin() as conn:
        conn.exec_driver_sql("INSERT INTO sources(key,name,url) VALUES ('test','Test','https://example.invalid')")
        tender, other = conn.exec_driver_sql("""
            INSERT INTO tenders(identity_namespace,official_id,title,source_key,url)
            VALUES ('test','one','First tender','test','https://example.invalid'),
                   ('test','two','Second tender','test','https://example.invalid') RETURNING id
        """).scalars().all()
        conn.execute(text("""
            INSERT INTO verification_jobs(tender_id,action,state)
            VALUES (:tender,'verify','partial'),(:other,'verify','blocked')
        """), {"tender": tender, "other": other})
        job_id = conn.execute(text("""
            INSERT INTO verification_jobs(tender_id,action,state,lease_token,lease_until)
            VALUES (:id,'verify','running',gen_random_uuid(),clock_timestamp()+interval '1 minute') RETURNING id
        """), {"id": tender}).scalar_one()
        conn.execute(text("""
            INSERT INTO verification_steps(job_id,kind,url,state,code,detail,digest)
            VALUES (:id,'document','https://private.invalid/token=secret','complete',NULL,
                    'Reused previously verified original.','private-document-digest'),
                   (:id,'related','https://private.invalid/blocked','blocked','CAPTCHA_REQUIRED',
                    'Document text and private access token should stay internal',NULL)
        """), {"id": job_id})
        conn.execute(text("""
            INSERT INTO verification_steps(job_id,kind,url)
            SELECT :id, 'related', 'https://private.invalid/pending/'||step
            FROM generate_series(1,:total) AS step
        """), {"id": job_id, "total": JOB_STAGE_LIMIT})

    response = client.get("/verification/jobs", params={"tender_id": str(tender), "limit": 1})
    assert response.status_code == 200, response.text
    assert "private.invalid" not in response.text
    assert "access token" not in response.text
    assert "private-document-digest" not in response.text
    assert response.json()["counts"] == {"partial": 1, "running": 1}
    [job] = response.json()["jobs"]
    assert job["id"] == job_id
    assert job["lease_expired"] is False
    assert job["steps_truncated"] is True
    assert len(job["steps"]) == JOB_STAGE_LIMIT
    assert job["steps"][:2] == [
        {"kind": "document", "state": "complete", "code": None, "detail": "Reused previously verified original."},
        {"kind": "related", "state": "blocked", "code": "CAPTCHA_REQUIRED",
         "detail": "The official portal requested human verification."},
    ]
    assert job["steps"][2]["state"] == "running"
    assert all(stage["state"] == "queued" for stage in job["steps"][3:])

    empty = client.get("/verification/jobs", params={"tender_id": str(other)}).json()["jobs"][0]
    assert empty["steps"] == []
    assert empty["steps_truncated"] is False

    with database_engine().begin() as conn:
        conn.execute(text("UPDATE verification_jobs SET lease_until=clock_timestamp() WHERE id=:id"), {"id": job_id})
    job = client.get("/verification/jobs", params={"limit": 1}).json()["jobs"][0]
    assert job["lease_expired"] is True
    assert job["steps"][2]["state"] == "queued"

    with database_engine().begin() as conn:
        conn.execute(text("""
            UPDATE verification_jobs SET state='partial',lease_token=NULL,lease_until=NULL WHERE id=:id
        """), {"id": job_id})
    job = client.get("/verification/jobs", params={"limit": 1}).json()["jobs"][0]
    assert job["state"] == "partial"
    assert job["steps"][1]["state"] == "blocked"
    assert job["steps"][2]["state"] == "not_reached"
