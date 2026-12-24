"""Read verification job history and the remaining eligible stages."""

from sqlalchemy import text

from critical_app.auto_verify_status import job_stage
from critical_app.verification_recovery import recovery_plan


JOB_STAGE_LIMIT = 32
STAGE_PRIORITY = "CASE WHEN kind='document' THEN 0 WHEN kind IN ('bilaspur_listing','rishikesh_listing','hll_listing','jammu_listing') THEN 1 WHEN kind='related' THEN 2 ELSE 3 END"


def job_history(conn, tender_id, limit):
    parameters = {"id": tender_id, "limit": limit, "stage_limit": JOB_STAGE_LIMIT + 1}
    condition = " WHERE (CAST(:id AS uuid) IS NULL OR tender_id=:id)"
    result = conn.execute(text("""
        WITH recent_jobs AS (
            SELECT id,tender_id,action,state,reason,error_code,created_at,started_at,finished_at,not_before,
                coalesce(lease_until > transaction_timestamp(),false) AS active_lease
            FROM verification_jobs
    """ + condition + """ ORDER BY id DESC LIMIT :limit
        )
        SELECT j.*,coalesce(s.stages,'[]'::jsonb) AS stages
        FROM recent_jobs j LEFT JOIN LATERAL (
            SELECT jsonb_agg(jsonb_build_object('kind',kind,'state',state,'code',code,
                'reused',detail='Reused previously verified original.') ORDER BY priority,id) AS stages
            FROM (
                SELECT id,kind,state,code,detail,""" + STAGE_PRIORITY + """ AS priority FROM verification_steps
                WHERE job_id=j.id ORDER BY priority,id LIMIT :stage_limit
            ) limited_steps
        ) s ON true ORDER BY j.id DESC
    """), parameters).mappings().all()
    counts = dict(conn.execute(
        text("SELECT state,count(*) FROM verification_jobs" + condition + " GROUP BY state"), parameters,
    ).all())
    diagnostics = {} if tender_id else None
    eligible = len(recovery_plan(conn, tender_id, include_unreached=True, diagnostics=diagnostics))
    history = []
    for row in result:
        job = dict(row)
        active_lease = job.pop("active_lease")
        stages = job.pop("stages")
        first_queued = True
        job["steps"] = []
        for stage in stages[:JOB_STAGE_LIMIT]:
            job["steps"].append(job_stage(stage, job["state"], active_lease, first_queued))
            if stage["state"] == "queued":
                first_queued = False
        job["steps_truncated"] = len(stages) > JOB_STAGE_LIMIT
        job["lease_expired"] = job["state"] == "running" and not active_lease
        history.append(job)
    summary = {"eligible": eligible, "pending": counts.get("queued", 0), "running": counts.get("running", 0)}
    result = {"jobs": history, "counts": counts, "summary": summary}
    if diagnostics is not None:
        result["recovery_stages"] = diagnostics.get(tender_id, [])
    return result
