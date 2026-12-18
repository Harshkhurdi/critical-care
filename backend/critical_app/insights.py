from datetime import date, datetime
from typing import Literal

from fastapi import APIRouter, HTTPException
from pydantic import BaseModel
from sqlalchemy import Connection, text
from sqlalchemy.exc import SQLAlchemyError

from critical_app.database import database_engine
from critical_app.overview import read_tender_register
from critical_app.readiness import schema_ready

router = APIRouter()


class SourceInsight(BaseModel):
    key: str
    name: str
    newly_discovered: int
    verified_active: int
    planned_pages: int
    completed_pages: int
    failed_pages: int
    captcha_pages: int
    last_completed_at: datetime | None


class VerificationBacklog(BaseModel):
    awaiting: int
    without_documents: int
    queued_or_running: int
    needs_attention: int


class BuyerActivity(BaseModel):
    buyer: str
    newly_discovered: int


class DocumentActivity(BaseModel):
    official_originals: int
    completed_document_checks: int
    document_checks_needing_attention: int
    recorded_amendments: int
    recorded_extensions: int


class WeeklyActivity(BaseModel):
    week: date
    discoveries: int
    completed_pages: int
    failed_pages: int
    jobs_finished: int
    jobs_complete: int
    retry_jobs_finished: int
    retry_jobs_complete: int
    official_original_bytes: int
    original_checks: int
    original_checks_complete: int
    job_seconds: int
    terminal_notices: int


class StageActivity(BaseModel):
    stage: str
    first_measured_at: datetime
    last_measured_at: datetime
    calls: int
    failures: int
    retried_calls: int
    duration_us: int
    byte_length: int | None


class TenderInsights(BaseModel):
    days: int
    since: datetime
    as_of: datetime
    sources: list[SourceInsight]
    verification: VerificationBacklog
    document_activity: DocumentActivity
    buyers: list[BuyerActivity]
    tenders_with_buyer: int
    buyer_count: int
    weekly_activity: list[WeeklyActivity]
    processing_stages: list[StageActivity]


def processing_stages(conn, parameters):
    return conn.execute(text("""
        WITH samples AS (
            SELECT measured_at,stage,calls,success,attempt,duration_us,byte_length FROM processing_measurements
            UNION ALL
            SELECT measured_at,CASE stage WHEN 'retrieve' THEN 'document_retrieval'
                WHEN 'extract_pdf' THEN 'pdf_extraction' WHEN 'extract_spreadsheet' THEN 'spreadsheet_extraction'
                WHEN 'persist' THEN 'database_persistence' END,1,success,attempt,duration_ms*1000,byte_length
            FROM attachment_measurements
            UNION ALL
            SELECT started_at,'verification_queue_wait',1,true,1,
                (extract(epoch FROM started_at-created_at)*1000000)::bigint,NULL::bigint
            FROM verification_jobs WHERE started_at>=created_at
                AND started_at>=greatest(:since,now()-interval '30 days')
        )
        SELECT stage,min(measured_at) AS first_measured_at,max(measured_at) AS last_measured_at,
            sum(calls) AS calls,coalesce(sum(calls) FILTER (WHERE NOT success),0) AS failures,
            coalesce(sum(calls) FILTER (WHERE attempt>1),0) AS retried_calls,
            sum(duration_us) AS duration_us,sum(byte_length) AS byte_length
        FROM samples WHERE measured_at>=greatest(:since,now()-interval '30 days') AND measured_at<=now()
        GROUP BY stage ORDER BY sum(duration_us) DESC,stage
    """), parameters).mappings()


def weekly_activity(conn, parameters):
    return conn.execute(text("""
        WITH originals AS (
            SELECT d.digest, min(d.imported_at) AS at, max(f.bytes) AS bytes
            FROM tender_documents d JOIN document_files f USING(digest)
            WHERE d.provenance='official_retrieval' GROUP BY d.digest
        ), events AS (
            SELECT first_seen AS at,'discovery' AS kind,1::bigint AS value FROM tenders WHERE review_state<>'excluded'
            UNION ALL SELECT completed_at,'page_complete',1 FROM scan_pages WHERE status='completed'
            UNION ALL SELECT last_attempt,'page_failed',1 FROM scan_pages WHERE status='failed'
            UNION ALL SELECT finished_at,'job_finished',1 FROM verification_jobs
            UNION ALL SELECT finished_at,'job_complete',1 FROM verification_jobs WHERE state='complete'
            UNION ALL SELECT finished_at,'retry_finished',1 FROM verification_jobs
                WHERE action IN ('retry_failures','resume_incomplete','retry_incomplete')
            UNION ALL SELECT finished_at,'retry_complete',1 FROM verification_jobs
                WHERE action IN ('retry_failures','resume_incomplete','retry_incomplete') AND state='complete'
            UNION ALL SELECT finished_at,'job_seconds',greatest(0,extract(epoch FROM finished_at-started_at)::bigint)
                FROM verification_jobs WHERE started_at IS NOT NULL
            UNION ALL SELECT at,'original_bytes',bytes FROM originals
            UNION ALL SELECT finished_at,'original_checked',1 FROM verification_steps WHERE kind='document'
            UNION ALL SELECT finished_at,'original_check_complete',1 FROM verification_steps WHERE kind='document' AND state='complete'
            UNION ALL SELECT min(observed_at),'terminal_notice',1 FROM verification_evidence
                WHERE field='effective_terminal_status' AND value IN ('cancelled','withdrawn','closed') GROUP BY tender_id,value
        )
        SELECT date_trunc('week',at AT TIME ZONE 'Asia/Kolkata')::date AS week,
            coalesce(sum(value) FILTER (WHERE kind='discovery'),0) AS discoveries,
            coalesce(sum(value) FILTER (WHERE kind='page_complete'),0) AS completed_pages,
            coalesce(sum(value) FILTER (WHERE kind='page_failed'),0) AS failed_pages,
            coalesce(sum(value) FILTER (WHERE kind='job_finished'),0) AS jobs_finished,
            coalesce(sum(value) FILTER (WHERE kind='job_complete'),0) AS jobs_complete,
            coalesce(sum(value) FILTER (WHERE kind='retry_finished'),0) AS retry_jobs_finished,
            coalesce(sum(value) FILTER (WHERE kind='retry_complete'),0) AS retry_jobs_complete,
            coalesce(sum(value) FILTER (WHERE kind='original_bytes'),0) AS official_original_bytes,
            coalesce(sum(value) FILTER (WHERE kind='original_checked'),0) AS original_checks,
            coalesce(sum(value) FILTER (WHERE kind='original_check_complete'),0) AS original_checks_complete,
            coalesce(sum(value) FILTER (WHERE kind='job_seconds'),0) AS job_seconds,
            coalesce(sum(value) FILTER (WHERE kind='terminal_notice'),0) AS terminal_notices
        FROM events WHERE at>=:since AND at<=now()
        GROUP BY week ORDER BY week DESC
    """), parameters).mappings().all()


def read_insights(conn: Connection, days: int) -> TenderInsights:
    period = conn.execute(text("""
        SELECT now() - make_interval(days => :days) AS since, now() AS as_of
    """), {"days": days}).mappings().one()
    tender_register = read_tender_register(conn, period["as_of"])
    active_ids = [row.key for row in tender_register if row.effective_procurement_status == "verified_active"]
    parameters = {"since": period["since"], "active_ids": active_ids}

    sources = conn.execute(text("""
        WITH discoveries AS (
            SELECT t.source_key, count(*) AS total FROM tenders t
            WHERE t.first_seen >= :since AND t.first_seen <= now() AND t.review_state <> 'excluded'
            GROUP BY t.source_key
        ), active AS (
            SELECT source_key, count(*) AS total FROM tenders
            WHERE id=ANY(CAST(:active_ids AS uuid[])) GROUP BY source_key
        ), scan_results AS (
            SELECT p.source_key, count(*) AS planned_pages,
                count(*) FILTER (WHERE p.status='completed') AS completed_pages,
                count(*) FILTER (WHERE p.status='failed') AS failed_pages,
                count(*) FILTER (WHERE p.status='failed' AND p.error_code='CAPTCHA_REQUIRED') AS captcha_pages,
                max(p.completed_at) AS last_completed_at
            FROM scans s JOIN scan_pages p ON p.scan_id=s.id
            WHERE s.started_at >= :since AND s.started_at <= now()
            GROUP BY p.source_key
        )
        SELECT s.key, s.name, coalesce(d.total,0) AS newly_discovered,
            coalesce(a.total,0) AS verified_active, coalesce(r.planned_pages,0) AS planned_pages,
            coalesce(r.completed_pages,0) AS completed_pages, coalesce(r.failed_pages,0) AS failed_pages,
            coalesce(r.captcha_pages,0) AS captcha_pages, r.last_completed_at
        FROM sources s LEFT JOIN discoveries d ON d.source_key=s.key
        LEFT JOIN active a ON a.source_key=s.key LEFT JOIN scan_results r ON r.source_key=s.key
        ORDER BY coalesce(d.total,0) DESC, s.name, s.key
    """), parameters).mappings().all()

    awaiting_ids = [
        tender.key for tender in tender_register if tender.primary_disposition == "awaiting_verification"
    ]
    verification = conn.execute(text("""
        WITH work AS (
            SELECT EXISTS (SELECT FROM tender_documents d WHERE d.tender_id=t.id) AS has_document,
                EXISTS (SELECT FROM verification_jobs j WHERE j.tender_id=t.id
                        AND j.state IN ('queued','running')) AS in_progress,
                (SELECT state FROM verification_jobs j WHERE j.tender_id=t.id ORDER BY j.id DESC LIMIT 1) AS last_state
            FROM tenders t WHERE t.id = ANY(CAST(:awaiting_ids AS uuid[]))
        )
        SELECT count(*) AS awaiting, count(*) FILTER (WHERE NOT has_document) AS without_documents,
            count(*) FILTER (WHERE in_progress) AS queued_or_running,
            count(*) FILTER (WHERE NOT in_progress AND last_state IN ('partial','blocked','failed')) AS needs_attention
        FROM work
    """), {"awaiting_ids": awaiting_ids}).mappings().one()

    document_activity = conn.execute(text("""
        WITH originals AS (
            SELECT digest,min(imported_at) AS first_seen FROM tender_documents
            WHERE provenance='official_retrieval' GROUP BY digest
        ), checks AS (
            SELECT count(*) FILTER (WHERE state='complete') AS completed_document_checks,
                count(*) FILTER (WHERE state IN ('partial','failed','blocked')) AS document_checks_needing_attention
            FROM verification_steps WHERE kind IN ('document','related') AND finished_at>=:since AND finished_at<=now()
        ), amendments AS (
            SELECT count(DISTINCT tender_id) FILTER (WHERE field='effective_amendment_date') AS recorded_amendments,
                count(DISTINCT tender_id) FILTER (WHERE field='deadline_extended') AS recorded_extensions
            FROM verification_evidence WHERE observed_at>=:since AND observed_at<=now()
                AND field IN ('effective_amendment_date','deadline_extended')
        )
        SELECT (SELECT count(*) FROM originals WHERE first_seen>=:since AND first_seen<=now()) AS official_originals,
            checks.*,amendments.* FROM checks CROSS JOIN amendments
    """), parameters).mappings().one()

    buyers = conn.execute(text("""
        WITH activity AS (
            SELECT btrim(t.buyer) AS buyer, count(*) AS newly_discovered
            FROM tenders t
            WHERE t.first_seen >= :since AND t.first_seen <= now() AND t.review_state <> 'excluded'
                AND btrim(t.buyer) <> ''
            GROUP BY btrim(t.buyer)
        )
        SELECT buyer, newly_discovered, (sum(newly_discovered) OVER ())::bigint AS tenders_with_buyer,
            count(*) OVER () AS buyer_count
        FROM activity ORDER BY newly_discovered DESC, buyer LIMIT 10
    """), parameters).mappings().all()
    return TenderInsights(
        days=days, since=period["since"], as_of=period["as_of"],
        sources=[SourceInsight.model_validate(row) for row in sources],
        verification=VerificationBacklog.model_validate(verification),
        document_activity=DocumentActivity.model_validate(document_activity),
        buyers=[BuyerActivity.model_validate(row) for row in buyers],
        tenders_with_buyer=buyers[0]["tenders_with_buyer"] if buyers else 0,
        buyer_count=buyers[0]["buyer_count"] if buyers else 0,
        weekly_activity=[WeeklyActivity.model_validate(row) for row in weekly_activity(conn, parameters)],
        processing_stages=[StageActivity.model_validate(row) for row in processing_stages(conn, parameters)],
    )


@router.get("/insights", response_model=TenderInsights)
def insights(days: Literal["7", "30", "90", "365"] = "30") -> TenderInsights:
    try:
        with database_engine().begin() as conn:
            conn.exec_driver_sql("SET TRANSACTION ISOLATION LEVEL REPEATABLE READ, READ ONLY")
            if not schema_ready(conn):
                raise HTTPException(503, "Database migrations are incomplete. Run local setup.")
            return read_insights(conn, int(days))
    except (ValueError, SQLAlchemyError):
        raise HTTPException(503, "Saved insights are unavailable. Check the local database in Settings.") from None
