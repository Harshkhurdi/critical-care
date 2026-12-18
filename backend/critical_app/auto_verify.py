"""Durable, fenced verification of the official public evidence behind discovered tenders."""
from datetime import datetime, timedelta, timezone
from collections import defaultdict
from hashlib import sha256
import json
import logging
from typing import Literal
from urllib.parse import urlsplit
from uuid import UUID, uuid4

from fastapi import APIRouter, HTTPException, Query
from pydantic import BaseModel, Field, model_validator
from sqlalchemy import text
from sqlalchemy.exc import SQLAlchemyError

from critical_app.adapters import gem
from critical_app.adapters.aiims_jammu import (
    DIRECT_JAMMU_AUTOMATION_ENABLED, HOST as JAMMU_HOST, JAMMU_RECORD_ENABLED,
)
from critical_app.adapters.gem_corrigenda import AmendmentLookupError
from critical_app.adapters.hites import document_route as hites_document_route
from critical_app.adapters.gem_global import LISTING as GTE_LISTING, check_ongoing as check_gte_ongoing
from critical_app.adapters.gem_public_status import check_cancellation
from critical_app.adapters.listings import (
    HIMALAYAN_PROCUREMENT_PUBLISHERS, INSTITUTIONAL_LEGAL_PUBLISHERS, JAMMU_PROCUREMENT_PUBLISHERS, stable_hash,
)
from critical_app.adapters.nic_chamba import REFERENCE as CHAMBA_REFERENCE, SOURCE_URL as CHAMBA_LISTING, fetch_chamba_submission_window
from critical_app.adapters.types import FetchError
from critical_app.auto_verify_evidence import evidence, explicit_deadline, mark_conflict, persist_document, publication_stamp
from critical_app.auto_verify_sources import (
    BILASPUR_LISTINGS, hll_position, INSTITUTION_LISTINGS, IST, JAMMU_LISTINGS, RISHIKESH_LISTINGS,
    advance_hll_listing, document_route, fetch_listing, hll_lookup_unit, indian_deadline, retrieve_document,
)
from critical_app.database import database_engine
from critical_app.delivery_geography import REVIEWED_DELIVERY_PINS
from critical_app.document_extract import MAX_DOCUMENT_BYTES, PARSER_VERSION, delivery_record, extract_document
from critical_app.documents import document_space_available, read_protected_original
from critical_app.jkmscl_covers import MACHINERY_EXTRACTION_REVIEWS
from critical_app.portal_route_policy import blocked_resource_sql, is_route_hold, record_resource_hold
from critical_app.processing_metrics import measure, measure_job
from critical_app.reviewed_gem_packages import REVIEWED_GEM_DELIVERY
from critical_app.reviewed_originals import REVIEWED_ORIGINALS, matching_reviewed_original
from critical_app.reverse_auction import check_result as check_auction_result
from critical_app.submission_windows import record_submission_window
from critical_app.verification_recovery import (
    add_evidence_inventory, classify_recovery, eligible_stages, enabled_sources, gap_report,
    observed_route_publishers, recovery_plan, restricted_publishers, route_host, stage_publisher, verification_operation,
)

router = APIRouter(prefix="/verification")
log = logging.getLogger(__name__)

REVIEWED_REPLAY_VERSION = "reviewed-originals-1"
REVIEWED_REPLAY_RECORDS = json.dumps([
    {"digest": record.digest, "url": record.url, "source": record.source,
     "listing": record.listing_id, "reference": record.reference, "note": record.scope_note}
    for record in REVIEWED_ORIGINALS.values() if record.scope_note
])
REVIEWED_REPLAY_ELIGIBLE = """
    EXISTS (
        SELECT FROM jsonb_to_recordset(CAST(:reviewed_records AS jsonb))
            AS r(digest text,url text,source text,listing text,reference text,note text)
        WHERE r.digest=d.digest AND r.url=d.source_url AND r.url=t.url AND r.source=t.source_key
          AND r.listing=t.official_id AND (t.verified_reference IS NULL OR t.verified_reference=r.reference)
          AND NOT EXISTS (
              SELECT FROM verification_evidence e WHERE e.tender_id=t.id AND e.document_hash=d.digest
                AND e.source_url=d.source_url AND e.field='purchase_scope_review' AND e.excerpt=r.note
          )
          AND NOT EXISTS (
              SELECT FROM verification_jobs j JOIN verification_steps s ON s.job_id=j.id
              WHERE j.tender_id=t.id AND j.action='reprocess_saved' AND s.url=d.source_url
                AND s.digest=d.digest AND s.state IN ('complete','partial')
                AND s.detail LIKE 'Saved document replay ' || :version || '. ' || :reviewed_version || '.%'
          )
    )
"""
DELIVERY_REPLAY_ELIGIBLE = """
    d.source_url=t.url AND f.kind='pdf'
    AND (
        (t.source_key IN ('gem','gem-global') AND
         CAST(:reviewed_delivery AS jsonb)->>t.official_id=d.digest AND
         (t.verified_reference IS NULL OR t.verified_reference=t.official_id))
        OR (t.source_key IN ('gem','hites') AND EXISTS (
            SELECT FROM jsonb_array_elements(
                CASE WHEN jsonb_typeof(f.findings->'destinations')='array'
                     THEN f.findings->'destinations' ELSE '[]'::jsonb END
            ) allocation
            WHERE allocation #>> '{geography,status}'='unknown'
              AND (allocation #>> '{geography,pin_code}')=ANY(:reviewed_pins)
        ))
    )
    AND NOT EXISTS (
        SELECT FROM verification_jobs j JOIN verification_steps s ON s.job_id=j.id
        WHERE j.tender_id=t.id AND j.action='reprocess_saved' AND s.url=d.source_url AND s.digest=d.digest
          AND s.state IN ('complete','partial') AND s.detail LIKE CASE
              WHEN CAST(:reviewed_delivery AS jsonb)->>t.official_id=d.digest THEN 'Reviewed delivery replay.%'
              ELSE 'Official postcode replay.%' END
    )
"""
REVIEWED_REPLAY_PARAMS = {
    "reviewed_records": REVIEWED_REPLAY_RECORDS, "reviewed_version": REVIEWED_REPLAY_VERSION,
    "reviewed_pins": list(REVIEWED_DELIVERY_PINS),
    "reviewed_delivery": json.dumps(REVIEWED_GEM_DELIVERY),
}


def apply_reviewed_postcodes(findings):
    allocations = []
    changed = False
    for row in findings.get("destinations", []):
        geography = row.get("geography") or {}
        if geography.get("status") != "unknown" or geography.get("pin_code") not in REVIEWED_DELIVERY_PINS:
            allocations.append(row)
            continue
        assessed = delivery_record(row["address"], row["location"], **{
            key: row.get(key) for key in ("reported_pin", "reported_district", "reported_state")
        })
        if assessed["geography"]["status"] != "unknown":
            row = {**row, **{key: assessed[key] for key in ("geography", "state", "district", "pin_code", "institution")}}
            changed = True
        allocations.append(row)
    if changed:
        return {**findings, "destinations": allocations, "reviewed_delivery_geography": True}
    return findings


class VerificationRequest(BaseModel):
    action: Literal["verify","verify_eligible","retry_incomplete","recheck_status","recheck_corrigenda",
                    "retry_failures","resume_incomplete","verify_closest","reprocess_saved"]
    tender_id: UUID | None = None
    limit: int = Field(250, ge=1, le=250)

    @model_validator(mode="after")
    def require_record(self):
        if self.action == "verify" and not self.tender_id:
            raise ValueError("Select a tender to verify.")
        return self


def reconcile_unverified_candidates(conn, *, limit=100, fresh_only=False, report_total=False, tender_id=None,
                                   prioritize_closing=False):
    """Queue overlooked tenders and exact unfinished checks without duplicating live work."""
    conn.execute(text("SELECT pg_advisory_xact_lock(712054303)"))
    candidates = recovery_plan(conn, tender_id, fresh_only=fresh_only, include_unreached=True,
                               prioritize_closing=prioritize_closing)
    default_action = "verify_closest" if prioritize_closing else "verify"
    reasons = {
        "reopened": "Official listing evidence changed. Waiting for a fresh check.",
        "stranded": "Discovered through an official listing. Waiting for document checks.",
        "retryable": "Waiting to retry the remaining eligible stages.",
    }
    queued = 0
    for candidate in candidates[:limit]:
        retry = candidate["reconcile_kind"] == "retryable"
        job_id = conn.scalar(text("""
            INSERT INTO verification_jobs(tender_id,action,initialized,reason)
            VALUES (:id,:action,:initialized,:reason)
            ON CONFLICT DO NOTHING RETURNING id
        """), {"id": candidate["id"], "action": "retry_failures" if retry else default_action,
                "initialized": retry, "reason": reasons[candidate["reconcile_kind"]]})
        if job_id:
            if retry:
                for step in candidate["stages"]:
                    add_step(conn, job_id, step["kind"], step["url"])
            queued += 1
    eligible = len(candidates) if report_total else len(candidates[:limit])
    return {"eligible": eligible, "queued": queued}


@router.post("/jobs")
def enqueue(request: VerificationRequest):
    parameters = {"tender": request.tender_id,"action":request.action,"sources":enabled_sources(),
                  "version": PARSER_VERSION, "limit": request.limit, **REVIEWED_REPLAY_PARAMS}
    with database_engine().begin() as conn:
        conn.execute(text("SELECT pg_advisory_xact_lock(712054303)"))
        if request.tender_id and not conn.scalar(text("SELECT 1 FROM tenders WHERE id=:tender"),parameters):
            raise HTTPException(404,"Tender record not found.")
        if request.action in {"verify_eligible", "verify_closest"}:
            return reconcile_unverified_candidates(
                conn, limit=request.limit, report_total=True, tender_id=request.tender_id,
                prioritize_closing=request.action == "verify_closest",
            )
        if request.action in {"retry_failures", "resume_incomplete"}:
            groups = defaultdict(list)
            for step in eligible_stages(conn, request.tender_id, include_unreached=request.action=="resume_incomplete",
                                        limit=request.limit):
                groups[step["tender_id"]].append(step)
            queued = 0
            for tender, steps in groups.items():
                job_id = conn.scalar(text("""INSERT INTO verification_jobs(tender_id,action,initialized,reason)
                    VALUES(:tender,:action,true,'Waiting to retry the remaining eligible stages.')
                    ON CONFLICT DO NOTHING RETURNING id"""), {"tender":tender,"action":request.action})
                if not job_id:
                    continue
                for step in steps:
                    add_step(conn, job_id, step["kind"], step["url"])
                queued += 1
            return {"eligible":len(groups),"queued":queued}
        rows = conn.execute(text(f"""
            WITH candidates AS MATERIALIZED (
                SELECT t.id,max(o.payload->>'listed_end_date') AS closing
                FROM tenders t LEFT JOIN source_observations o ON o.tender_id=t.id
                WHERE (CAST(:tender AS uuid) IS NULL OR t.id=:tender)
                    AND t.review_state<>'excluded' AND {JAMMU_RECORD_ENABLED}
                    AND (:action IN ('verify','reprocess_saved') OR t.source_key=ANY(:sources) OR o.source_key=ANY(:sources))
                    AND (:action<>'retry_incomplete' OR (SELECT j.state FROM verification_jobs j
                         WHERE j.tender_id=t.id ORDER BY j.id DESC LIMIT 1) IN ('partial','blocked','failed'))
                    AND (:action<>'reprocess_saved' OR EXISTS (
                        SELECT FROM tender_documents d JOIN document_files f USING(digest) WHERE d.tender_id=t.id
                          AND d.provenance='official_retrieval'
                          AND (d.manual_amendment_at IS NOT NULL OR NOT EXISTS (
                              SELECT FROM attachment_inspections a WHERE a.url=d.source_url AND a.digest=d.digest)) AND ((
                              f.findings->>'parser_version' IS DISTINCT FROM :version OR NOT EXISTS (
                                  SELECT FROM verification_evidence e WHERE e.tender_id=t.id AND e.document_hash=d.digest
                                      AND e.parser_version=:version
                              )) AND NOT EXISTS (
                                  SELECT FROM verification_jobs j JOIN verification_steps s ON s.job_id=j.id
                                  WHERE j.tender_id=t.id AND j.action='reprocess_saved' AND s.url=d.source_url
                                      AND s.digest=d.digest AND s.state IN ('complete','partial')
                                      AND s.detail LIKE 'Saved document replay ' || :version || '.%'
                              ) OR {REVIEWED_REPLAY_ELIGIBLE} OR ({DELIVERY_REPLAY_ELIGIBLE}))
                    ))
                GROUP BY t.id
            ), queued AS (
                INSERT INTO verification_jobs(tender_id,action) SELECT id,:action FROM candidates c
                WHERE NOT EXISTS (SELECT FROM verification_jobs j WHERE j.tender_id=c.id AND j.state IN ('queued','running'))
                ORDER BY (closing >= to_char(now() AT TIME ZONE 'Asia/Kolkata','YYYY-MM-DD')) DESC NULLS LAST,
                    closing NULLS LAST,id LIMIT :limit ON CONFLICT DO NOTHING RETURNING id
            )
            SELECT (SELECT count(*) FROM candidates) AS eligible,(SELECT count(*) FROM queued) AS queued
        """),parameters).mappings().one()
        return dict(rows)


@router.get("/gaps")
def verification_gaps(include_inventory: bool = False):
    with database_engine().begin() as conn:
        conn.exec_driver_sql("SET TRANSACTION ISOLATION LEVEL REPEATABLE READ, READ ONLY")
        report = gap_report(conn)
        diagnostics = {}
        pending = eligible_stages(conn, include_unreached=True, limit=None, diagnostics=diagnostics)
        for row in report["candidates"]:
            row["recovery_stages"] = diagnostics.get(row["key"], [])
        if include_inventory:
            add_evidence_inventory(conn, report["candidates"])
    retryable = {row["tender_id"] for row in pending}
    report["summary"]["retryable_tenders"] = len(retryable)
    classify_recovery(report, retryable)
    return report


JOB_STAGE_LIMIT = 32
STAGE_PRIORITY = "CASE WHEN kind='document' THEN 0 WHEN kind IN ('bilaspur_listing','rishikesh_listing','hll_listing','jammu_listing') THEN 1 WHEN kind='related' THEN 2 ELSE 3 END"
GEM_DEADLINE_CONFLICT = "GeM's current listing timestamp and official document deadline differ."
MIRROR_DEADLINE_CONFLICT = "An official listing date still disagrees after checking the linked amendments."
INDEPENDENT_STATUS = {"gte_status": GTE_LISTING, "ra_status": gem.LISTING, "gem_cancellation": gem.LISTING}
VERIFICATION_HOLD = blocked_resource_sql(host=":host", url=":url", method=":method",
                                         page_key=":page_key", source_key=":source_key")
SKIMS_REFERENCE = "GEM/2026/B/7610104"
SKIMS_ORIGINAL = f"{gem.ORIGIN}/showbidDocument/9407843"
SKIMS_ARTICLES = {
    "10719": "10719-cancellation-notice-for-gem-bid-no-gemb20267610104-dated-23062026-for-procurement-of-mid-end-ventilators-at-skims-soura-srinagar.html",
    "10593": "10593-pre-bid-meeting-reference-gem-bid-vide-no-gem2026b7610104-dated-23062026.html",
}
SKIMS_IMPORTS = "https://skims.ac.in/index.php/tenders/51-materials-management-imports/"
STAGE_CODE_DETAILS = {
    "ACCESS_DENIED": "The official portal denied access.",
    "AMENDMENT_DATE_UNVERIFIED": "The amendment's publication date could not be verified.",
    "AMENDMENT_DEADLINE_UNVERIFIED": "The revised deadline or amendment chronology is unresolved.",
    "AMENDMENT_REVIEW": "Review the linked notice for legal or technical changes.",
    "RA_STAGE_UNVERIFIED": "The official auction schedule is saved. Verify current auction stage and supplier eligibility separately.",
    "MATERIAL_AMENDMENT_REVIEW": "Review the buyer's amended terms and the linked technical documents.",
    "AUTH_REQUIRED": "The official portal requires sign-in.",
    "CAPTCHA_REQUIRED": "The official portal requested human verification.",
    "DEADLINE_UNVERIFIED": "The deadline or its publication date could not be verified.",
    "DOCUMENT_ERROR": "The official document could not be read or parsed.",
    "DUPLICATE_REFERENCE": "Another tender already owns this exact issuer reference.",
    "LOW_DISK_SPACE": "The document check is on hold until local disk space is available.",
    "EFFECTIVE_TIME_UNCONFIRMED": "The ongoing listing did not corroborate the exact closing instant.",
    "EXCLUDED": "The tender or institution was excluded from automatic processing.",
    "EXTRACTION_FAILED": "The official document was retained and its fields require manual review.",
    "FIELD_CONFLICT": "Conflicting official fields require review.",
    "HTTP_ERROR": "The official portal returned an HTTP error.",
    "IDENTITY_MISMATCH": "The official document identifies a different tender.",
    "IDENTITY_UNCONFIRMED": "The official document did not establish a matching tender reference.",
    "INSTITUTION_EXCLUDED": "The official document identified an excluded institution.",
    "ITEM_UNCONFIRMED": "The document did not establish a qualifying purchase line.",
    "LISTING_UNCONFIRMED": "The official listing did not establish a unique matching tender.",
    "NETWORK_ERROR": "The official portal connection failed.",
    "PARSE_ERROR": "The official response could not be interpreted.",
    "PERSISTENCE_ERROR": "The stage result could not be saved locally.",
    "RATE_LIMITED": "The official portal requested a pause.",
    "REDIRECT_DISALLOWED": "The official portal redirected the reviewed request.",
    "RESPONSE_TOO_LARGE": "The official response exceeded the size limit.",
    "ROBOTS_DISALLOWED": "The official portal's robots rules disallow this request.",
    "ROBOTS_UNVERIFIED": "The official portal's robots rules require review.",
    "TERMINAL_STATUS_UNRESOLVED": "The terminal status requires matching, in-effect official evidence.",
    "TIMEOUT": "The official portal exceeded the request time limit.",
    "TLS_VERIFICATION_FAILED": "The official portal's TLS certificate could not be verified.",
    "UNEXPECTED_RESPONSE": "The official portal returned an unexpected response.",
    "UNSUPPORTED_PAGE": "The requested page is outside the reviewed listing scope.",
    "UNSUPPORTED_ROUTE": "No reviewed public route is available for this check.",
    "VERIFICATION_ERROR": "The verification stage failed unexpectedly.",
    "USER_DISABLED": "Direct verification through the separate AIIMS Jammu register is disabled.",
}
STAGE_COMPLETE_DETAILS = {
    "document": "Purchased-item and available tender fields recorded.",
    "related": "Dated, tender-specific amendment fields recorded.",
    "bilaspur_listing": "Matching institutional row and its linked notices were checked.",
    "rishikesh_listing": "Matching institutional row and its linked notices were checked.",
    "hll_listing": "Matching institutional row and its linked notices were checked.",
    "jammu_listing": "Matching AIIMS Jammu register entries and listed notices were checked.",
    "gem_status": "Current ongoing status and exact closing instant matched the official bid.",
    "chamba_submission": "The exact official submission window was saved.",
    "gte_status": "The matching GTE result and reported clocks were saved. Legal clearance remains separate.",
    "ra_status": "The matching reverse-auction stage and parent evidence were saved.",
    "gem_cancellation": "GeM confirmed the cancellation against the protected bid original.",
}
STAGE_STATE_DETAILS = {
    "queued": "Waiting for the verification worker.",
    "running": "The verification worker is checking this stage.",
    "partial": "The check left official evidence unresolved.",
    "blocked": "The check could not proceed.",
    "failed": "The check failed.",
    "excluded": "The stage was excluded from automatic processing.",
    "not_reached": "The job ended before this stage ran.",
}


def job_stage(row, job_state, active_lease, first_queued):
    kind, state, code = row["kind"], row["state"], row["code"]
    if state == "queued":
        if job_state == "running" and active_lease and first_queued:
            state = "running"
        elif job_state not in {"queued", "running"}:
            state = "not_reached"
    if state == "complete":
        detail = ("Reused previously verified original." if row["reused"] else STAGE_COMPLETE_DETAILS.get(kind, "Official evidence recorded."))
    else:
        detail = STAGE_CODE_DETAILS.get(code, STAGE_STATE_DETAILS.get(state, "Stage result recorded."))
    return {"kind": kind, "state": state, "code": code if code in STAGE_CODE_DETAILS else None, "detail": detail}


@router.get("/jobs")
def jobs(tender_id: UUID | None = None, limit: int = Query(default=50, ge=1, le=250)):
    with database_engine().connect() as conn:
        conn.exec_driver_sql("SET TRANSACTION ISOLATION LEVEL REPEATABLE READ, READ ONLY")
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


def lock_tender(conn, tender_id):
    return conn.execute(text(f"""SELECT t.*, {JAMMU_RECORD_ENABLED} AS automatic_record,
        v.checked_at IS NOT NULL AS manual_legal,v.checked_at AS manual_checked_at,
        v.status AS manual_status,v.source_url AS manual_source_url,
        EXISTS(SELECT FROM manual_review_decisions r WHERE r.tender_id=t.id) AS manual_review
        FROM tenders t LEFT JOIN LATERAL (SELECT checked_at,status,source_url FROM tender_verifications
            WHERE tender_id=t.id ORDER BY checked_at DESC,id DESC LIMIT 1) v ON true
        WHERE t.id=:id FOR NO KEY UPDATE OF t"""),{"id":tender_id}).mappings().one()


def add_step(conn, job_id, kind, url):
    if kind in {"document","related"}:
        route = document_route(url)
        if not route:
            if isinstance(url, str) and url:
                record_unsupported_step(conn, job_id, kind, url)
            return
        url = route[0]
    conn.execute(text("""INSERT INTO verification_steps(job_id,kind,url) VALUES (:job,:kind,:url)
        ON CONFLICT DO NOTHING"""),{"job":job_id,"kind":kind,"url":url})


def record_unsupported_step(conn, job_id, kind, identity, *, listing_scope=False):
    if listing_scope:
        marker = identity
        detail = "Check the attachments on this official listing and record an official source check against the listing URL."
    else:
        marker = "unsupported:" + sha256(identity.encode()).hexdigest()
        detail = "A listed attachment is outside the reviewed retrieval routes. Check it manually."
    conn.execute(text("""
        INSERT INTO verification_steps(job_id,kind,url,state,code,detail,finished_at)
        VALUES (:job,:kind,:marker,'blocked','UNSUPPORTED_ROUTE',:detail,clock_timestamp())
        ON CONFLICT DO NOTHING
    """), {"job": job_id, "kind": kind, "marker": marker, "detail": detail})


def related_steps(conn, job, payload, listing_url):
    links = payload.get("linked_notices") or []
    for link in links[:20]:
        if isinstance(link,dict):
            add_step(conn,job["id"],"related",link.get("url"))
    if len(links) > 20 or payload.get("unreviewed_related_count", 0):
        record_unsupported_step(conn, job["id"], "related", listing_url, listing_scope=True)


def skims_archive(conn):
    rows = conn.execute(text("""
        SELECT id,tender_id,payload FROM source_observations
        WHERE source_key='skims' AND observation_key=ANY(:keys)
            AND payload->>'reference'=:ref AND payload->>'kind'='supplemental'
    """), {"keys": [stable_hash("skims", article) for article in SKIMS_ARTICLES], "ref": SKIMS_REFERENCE}).mappings()
    return [row for row in rows if (slug := SKIMS_ARTICLES.get(row["payload"].get("listing_notice_id")))
            and row["payload"].get("notice_url") == SKIMS_IMPORTS + slug
            and row["payload"].get("listed_references") == [SKIMS_REFERENCE]]


def prepare_skims_cancellation(conn):
    # Reconcile both earlier scans and newly discovered copies of the reviewed articles.
    articles = skims_archive(conn)
    if (not any(row["payload"]["listing_notice_id"] == "10719" for row in articles)
            or all(row["tender_id"] for row in articles)):
        return
    namespace = "gem:issuer-id:" + SKIMS_REFERENCE
    conn.execute(text("SELECT pg_advisory_xact_lock(hashtextextended(:namespace,101))"), {"namespace": namespace})
    owners = conn.execute(text("""
        SELECT id,review_state FROM tenders
        WHERE verified_reference=:ref OR (upper(official_id)=:ref AND
            (identity_namespace=:namespace OR source_key IN ('gem','gem-global','aiims-bilaspur','hll','icmr')))
        LIMIT 2
    """), {"ref": SKIMS_REFERENCE, "namespace": namespace}).all()
    if len(owners) > 1 or (owners and owners[0].review_state == "excluded"):
        return
    tender_id = owners[0].id if owners else conn.scalar(text("""
        INSERT INTO tenders(identity_namespace,official_id,title,source_key,url)
        SELECT :namespace,:ref,'ICU ventilators · ' || :ref,key,:url FROM sources WHERE key='gem'
        RETURNING id
    """), {"namespace": namespace, "ref": SKIMS_REFERENCE, "url": SKIMS_ORIGINAL})
    if not tender_id or any(row["tender_id"] and row["tender_id"] != tender_id for row in articles):
        return
    updated = conn.execute(text("""
        UPDATE source_observations SET tender_id=:tender WHERE id=ANY(:ids) AND tender_id IS NULL RETURNING id
    """), {"tender": tender_id, "ids": [row["id"] for row in articles]}).scalars().all()
    if not any(row["id"] in updated and row["payload"]["listing_notice_id"] == "10719" for row in articles):
        return
    job = conn.scalar(text("""
        INSERT INTO verification_jobs(tender_id,action,reason) VALUES(:tender,'verify',
            'The archived SKIMS cancellation requires the GeM original and the exact cancelled-bid result.')
        ON CONFLICT DO NOTHING RETURNING id
    """), {"tender": tender_id})
    if not job:
        job = conn.scalar(text("""SELECT id FROM verification_jobs WHERE tender_id=:tender
            AND state IN ('queued','running') FOR UPDATE"""), {"tender": tender_id})
    if job:
        add_step(conn, job, "document", SKIMS_ORIGINAL)
        add_step(conn, job, "gem_cancellation", gem.LISTING)


def initialize(conn, job, tender):
    if job["action"] == "reprocess_saved":
        conn.execute(text(f"""INSERT INTO verification_steps(job_id,kind,url,digest)
            SELECT DISTINCT ON (d.source_url) :job,CASE WHEN d.manual_amendment_at IS NOT NULL OR EXISTS (
                SELECT FROM verification_steps old JOIN verification_jobs j ON j.id=old.job_id
                  WHERE j.tender_id=:tender AND old.url=d.source_url AND old.kind='related')
                THEN 'related' ELSE 'document' END,d.source_url,d.digest
            FROM tender_documents d JOIN document_files f USING(digest) JOIN tenders t ON t.id=d.tender_id
            WHERE d.tender_id=:tender AND d.provenance='official_retrieval' AND d.source_url IS NOT NULL
                AND (d.manual_amendment_at IS NOT NULL OR NOT EXISTS (
                    SELECT FROM attachment_inspections a WHERE a.url=d.source_url AND a.digest=d.digest))
                AND ((f.findings->>'parser_version' IS DISTINCT FROM :version OR NOT EXISTS (
                    SELECT FROM verification_evidence e WHERE e.tender_id=:tender AND e.document_hash=d.digest
                       AND e.parser_version=:version))
                AND NOT EXISTS (SELECT FROM verification_jobs j JOIN verification_steps s ON s.job_id=j.id
                    WHERE j.tender_id=:tender AND j.action='reprocess_saved' AND s.url=d.source_url
                        AND s.digest=d.digest AND s.state IN ('complete','partial')
                        AND s.detail LIKE 'Saved document replay ' || :version || '.%')
                    OR {REVIEWED_REPLAY_ELIGIBLE} OR ({DELIVERY_REPLAY_ELIGIBLE}))
            ORDER BY d.source_url,d.imported_at DESC ON CONFLICT DO NOTHING
        """), {"job":job["id"], "tender":tender["id"], "version":PARSER_VERSION, **REVIEWED_REPLAY_PARAMS})
        conn.execute(text("UPDATE verification_jobs SET initialized=true WHERE id=:id"), {"id":job["id"]})
        return
    rows = conn.execute(text("""SELECT DISTINCT ON(source_key,listing_url) source_key,listing_url,payload
        FROM source_observations WHERE tender_id=:id AND source_key=ANY(:sources)
          AND NOT (source_key=ANY(:legal_sources) AND coalesce((payload->>'legal_notice')='true',false))
        ORDER BY source_key,listing_url,coalesce(reappeared_at,observed_at) DESC,id DESC"""),
        {"id":tender["id"],"sources":enabled_sources(),
         "legal_sources":list(INSTITUTIONAL_LEGAL_PUBLISHERS)}).mappings().all()
    related = conn.execute(text("""
        SELECT DISTINCT source_key,listing_url,payload FROM source_observations
        WHERE tender_id=:id AND source_key=ANY(:sources) AND payload->>'legal_notice'='true'
    """), {"id":tender["id"],"sources":list(INSTITUTIONAL_LEGAL_PUBLISHERS)}).mappings().all()
    for row in related:
        if row["source_key"] == "hll" and hll_position(row["listing_url"]):
            add_step(conn, job["id"], "hll_listing", row["listing_url"])
        else:
            add_step(conn, job["id"], "related", row["payload"].get("url"))
        related_steps(conn, job, row["payload"], row["listing_url"])
    full = job["action"] in {"verify","verify_eligible","retry_incomplete","verify_closest"}
    jammu = conn.execute(text("""
        SELECT DISTINCT ON (observation_key) listing_url,payload
        FROM source_observations WHERE tender_id=:id AND source_key='aiims-jammu'
          AND payload ? 'listing_title'
        ORDER BY observation_key,observed_at DESC,id DESC
    """), {"id": tender["id"]}).mappings().all() if DIRECT_JAMMU_AUTOMATION_ENABLED else []
    if full and tender["source_key"] in enabled_sources():
        add_step(conn,job["id"],"document",tender["url"])
    for row in rows:
        if row["source_key"] == "aiims-jammu":
            continue
        if full:
            add_step(conn,job["id"],"document",row["payload"].get("url"))
        related_steps(conn,job,row["payload"],row["listing_url"])
        if row["source_key"]=="aiims-bilaspur" and row["listing_url"] in BILASPUR_LISTINGS:
            add_step(conn,job["id"],"bilaspur_listing",row["listing_url"])
        if row["source_key"]=="aiims-rishikesh" and row["listing_url"] in RISHIKESH_LISTINGS:
            add_step(conn,job["id"],"rishikesh_listing",row["listing_url"])
        if row["source_key"]=="hll" and hll_position(row["listing_url"]):
            add_step(conn,job["id"],"hll_listing",row["listing_url"])
    for row in jammu:
        payload = row["payload"]
        if row["listing_url"] in JAMMU_LISTINGS:
            add_step(conn, job["id"], "jammu_listing", row["listing_url"])
        if payload["kind"] == "supplemental":
            add_step(conn, job["id"], "related", payload.get("url"))
        elif full and payload["kind"] in {"tender", "quotation"}:
            add_step(conn, job["id"], "document", payload.get("url"))
        related_steps(conn, job, payload, row["listing_url"])
    ref = tender["verified_reference"] or tender["official_id"]
    if tender["source_key"] == "hp-etenders" and ref == CHAMBA_REFERENCE:
        add_step(conn, job["id"], "chamba_submission", CHAMBA_LISTING)
    gem_publishers = {"gem", "hites", "gmc-almora", *JAMMU_PROCUREMENT_PUBLISHERS, *HIMALAYAN_PROCUREMENT_PUBLISHERS}
    has_gem_listing = (tender["source_key"] in gem_publishers | {"aiims-rishikesh", "hll"}
                       or bool(jammu) or any(row["source_key"] in gem_publishers for row in rows))
    has_cancellation = ref == SKIMS_REFERENCE and any(row["tender_id"] == tender["id"]
            and row["payload"]["listing_notice_id"] == "10719" for row in skims_archive(conn))
    if has_cancellation:
        if full:
            add_step(conn, job["id"], "document", SKIMS_ORIGINAL)
        add_step(conn, job["id"], "gem_cancellation", gem.LISTING)
    elif gem.BID_NUMBER.fullmatch(ref) and "/R/" not in ref and has_gem_listing:
        add_step(conn,job["id"],"gem_status",gem.LISTING)
    if gem.BID_NUMBER.fullmatch(ref) and "/B/" in ref and (tender["source_key"] == "gem-global"
            or any(row["source_key"] == "gem-global" for row in rows)):
        add_step(conn, job["id"], "gte_status", GTE_LISTING)
    if gem.BID_NUMBER.fullmatch(ref) and "/R/" in ref and has_gem_listing:
        add_step(conn, job["id"], "ra_status", gem.LISTING)
    conn.execute(text("UPDATE verification_jobs SET initialized=true WHERE id=:job"),{"job":job["id"]})


def finish_job(conn, job, state, reason, code=None, delay=0):
    conn.execute(text("""UPDATE verification_jobs SET state=:state,reason=:reason,error_code=:code,
        lease_token=NULL,lease_until=NULL,not_before=clock_timestamp()+(:delay * interval '1 second'),
        finished_at=CASE WHEN :state='queued' THEN NULL ELSE clock_timestamp() END WHERE id=:job"""),
        {"job":job["id"],"state":state,"reason":reason[:1000],"code":code,"delay":delay})


def clear_unconfirmed_open(conn, tender):
    if tender["procurement_status"] == "open" and not tender["manual_legal"]:
        conn.execute(text("UPDATE tenders SET procurement_status='unknown',verification_at=NULL WHERE id=:id"),
                     {"id": tender["id"]})
        return True
    return False


def finish_checks(conn, job, tender):
    steps = conn.execute(text("SELECT kind,state,code,detail FROM verification_steps WHERE job_id=:id ORDER BY id"),
                         {"id":job["id"]}).mappings().all()
    if not steps:
        finish_job(conn,job,"partial","No reviewed official route is available for this requested check.","UNSUPPORTED_ROUTE")
        return
    if any(s["state"]=="excluded" for s in steps):
        finish_job(conn,job,"blocked","Institution excluded from automatic processing.","INSTITUTION_EXCLUDED")
        return
    problems = list(dict.fromkeys(s["detail"] for s in steps if s["state"] != "complete"))
    listing_dates = conn.execute(text("""
        SELECT DISTINCT value,source_url,excerpt LIKE 'Published closing date %' AS original_listing_date
        FROM verification_evidence
        WHERE job_id=:id AND field='listing_effective_date'
    """), {"id": job["id"]}).all()
    original_dates = set()
    if listing_dates and any(s["kind"] == "gem_status" and s["state"] == "complete" for s in steps):
        original_dates = set(conn.execute(text("""
            SELECT DISTINCT left(value,10) FROM verification_evidence
            WHERE tender_id=:tender AND field='original_deadline' AND EXISTS (
                SELECT FROM verification_evidence WHERE job_id=:job
                    AND field='gem_corrigendum_result' AND value='extension')
        """), {"tender":tender["id"],"job":job["id"]}).scalars())
    mismatches = [url for value,url,original in listing_dates if tender["deadline_date"]
                  and value != tender["deadline_date"].isoformat() and not (original and value in original_dates)]
    if mismatches:
        mark_conflict(conn, job, MIRROR_DEADLINE_CONFLICT, sorted(mismatches)[0])
        problems.append("Official listing and document deadlines still disagree.")
    elif original_dates and tender["auto_verification_conflict"] and not tender["manual_legal"]:
        conn.execute(text("""UPDATE tenders SET auto_verification_conflict=EXISTS (
            SELECT FROM verification_evidence e WHERE e.tender_id=:id AND e.field='conflict'
                AND NOT (e.value=:conflict AND e.source_url=ANY(:checked_mirrors))
                AND NOT (e.value=:gem_conflict AND e.source_url=:gem_listing)) WHERE id=:id"""),
            {"id":tender["id"],"conflict":MIRROR_DEADLINE_CONFLICT,
             "checked_mirrors":sorted({url for _,url,_ in listing_dates}),
             "gem_conflict":GEM_DEADLINE_CONFLICT,"gem_listing":gem.LISTING})
        tender = lock_tender(conn, job["tender_id"])
    holds = conn.execute(text("SELECT kind,url FROM pending_tender_legal_review WHERE tender_id=:id"),
                         {"id":tender["id"]}).all()
    amendment_unresolved = any(kind == "amendment" and not url.startswith("manual-document:") for kind, url in holds)
    cleared_open = amendment_unresolved and clear_unconfirmed_open(conn, tender)
    if amendment_unresolved:
        problems.append("A known linked amendment still requires official verification.")
    if any(url.startswith("manual-document:") for _, url in holds):
        problems.append("An imported amendment requires review of the exact document.")
    if any(kind == "listing_change" for kind, _ in holds):
        problems.append("A changed official listing still requires verification.")
    checked_gem_amendments = conn.scalar(text("""SELECT EXISTS(SELECT FROM verification_evidence
        WHERE job_id=:id AND field='gem_corrigendum_result')"""), {"id":job["id"]})
    if (any(s["kind"] == "gem_status" for s in steps) and not checked_gem_amendments
            and not any(s["kind"] in INSTITUTION_LISTINGS for s in steps)):
        problems.append("This GeM route checks the original and ongoing status. Independent amendment coverage is unavailable.")
    line_checks = conn.execute(text("""
        SELECT EXISTS(SELECT FROM tender_items WHERE tender_id=:id AND classification='confirmed'),
               EXISTS(SELECT FROM current_tender_regions WHERE tender_id=:id),
               EXISTS(SELECT FROM verified_equipment_destinations WHERE tender_id=:id)
    """), {"id":tender["id"]}).one()
    has_equipment, has_target, has_link = line_checks
    if not has_equipment:
        problems.append("Qualifying purchased equipment is unconfirmed.")
    if not has_target:
        problems.append("Target delivery location is unverified.")
    if has_equipment and has_target and not has_link:
        problems.append("The official delivery evidence does not identify the qualifying equipment line.")
    if not tender["deadline_verified"]:
        problems.append("Submission time is unpublished or unverified.")
    if cleared_open or tender["procurement_status"]=="unknown" or not tender["verification_at"]:
        problems.append("Current procurement status has no official confirmation.")
    elif tender["verification_at"] < datetime.now(timezone.utc) - timedelta(days=7):
        problems.append("The last authoritative status check is outside the seven-day freshness window.")
    if tender["auto_verification_conflict"]:
        problems.append("Official evidence conflicts and needs review.")
    if not problems:
        finish_job(conn,job,"complete","Official fields and current status checks completed.")
    else:
        blocked = all(s["state"]=="blocked" for s in steps)
        code = next((s["code"] for s in steps if s["code"]),None)
        finish_job(conn,job,"blocked" if blocked else "partial"," ".join(problems),code)


def claim():
    with database_engine().begin() as conn:
        if conn.scalar(text("""
            SELECT EXISTS(
                SELECT FROM verification_listing_changes c
                WHERE NOT EXISTS (SELECT FROM verification_jobs j WHERE j.tender_id=c.tender_id AND (
                    j.state IN ('queued','running') OR j.action<>'reprocess_saved' AND j.created_at>c.changed_at
                ))
            )
        """)):
            reconcile_unverified_candidates(conn, limit=25, fresh_only=True)
        prepare_skims_cancellation(conn)
        conn.execute(text("""
            INSERT INTO verification_jobs(tender_id,action,reason)
            SELECT t.id,CASE WHEN t.source_key='gem' THEN 'recheck_status' ELSE 'verify' END,
                'The published submission window has opened. Waiting for a current official check.'
            FROM current_submission_windows w JOIN tenders t ON t.id=w.tender_id
            WHERE w.observed_at<w.opens_at AND w.opens_at<=now() AND w.closes_at>now()
              AND t.review_state<>'excluded' AND t.procurement_status NOT IN ('cancelled','withdrawn')
              AND (t.source_key='gem' OR (t.source_key='hp-etenders' AND t.official_id=:chamba))
              AND NOT EXISTS (SELECT FROM verification_jobs j WHERE j.tender_id=t.id AND (
                    j.state IN ('queued','running') OR j.created_at>=w.opens_at AND j.action IN ('verify','recheck_status')))
            ORDER BY w.opens_at,t.id LIMIT 25 ON CONFLICT DO NOTHING
        """), {"chamba": CHAMBA_REFERENCE})
        job = conn.execute(text("""SELECT * FROM verification_jobs WHERE
            (state='queued' AND not_before<=clock_timestamp()) OR
            (state='running' AND lease_until<=clock_timestamp())
            ORDER BY (started_at IS NULL),action NOT IN ('recheck_status','recheck_corrigenda'),not_before,id
            FOR UPDATE SKIP LOCKED LIMIT 1""")).mappings().first()
        if not job:
            return None
        tender = lock_tender(conn,job["tender_id"])
        if tender["review_state"]=="excluded" or not tender["automatic_record"]:
            finish_job(conn,job,"blocked","Institution or tender excluded from automatic processing.","EXCLUDED")
            return {}
        if not job["initialized"]:
            initialize(conn,job,tender)
        elif tender["source_key"] == "hites" and job["action"] in {
            "verify", "verify_eligible", "retry_incomplete", "verify_closest",
        } and hites_document_route(tender["url"]):
            # An older job may already have initialized against the public register URL.
            # Recover the newly attributable PDF in the same job without altering its history.
            add_step(conn, job["id"], "document", tender["url"])
            linked = conn.execute(text("""
                SELECT DISTINCT ON (listing_url) listing_url,payload
                FROM source_observations WHERE tender_id=:id AND source_key='hites'
                  AND payload->>'url'=:original
                ORDER BY listing_url,coalesce(reappeared_at,observed_at) DESC,id DESC
            """), {"id": tender["id"], "original": tender["url"]}).mappings()
            for record in linked:
                related_steps(conn, job, record["payload"], record["listing_url"])
        # A slow publisher must not defer an independently accessible check. The
        # selected host is locked and checked again before issuing a request.
        step = conn.execute(text("""SELECT s.* FROM verification_steps s
            LEFT JOIN scan_hosts h ON h.host=split_part(s.url,'/',3)
            WHERE s.job_id=:job AND s.state='queued'
            ORDER BY coalesce(greatest(h.next_allowed,h.lease_until)>now(),false),
            """ + STAGE_PRIORITY + ",s.id LIMIT 1"),{"job":job["id"]}).mappings().first()
        if not step:
            finish_checks(conn,job,tender)
            return {}
        # Cache pages briefly to avoid repeatedly requesting the same cross-publication list for several candidates.
        if not DIRECT_JAMMU_AUTOMATION_ENABLED and job["action"] != "reprocess_saved" and (
            step["kind"] == "jammu_listing" or route_host(step["url"]) == JAMMU_HOST
        ):
            conn.execute(text("""UPDATE verification_steps SET state='blocked',code='USER_DISABLED',
                detail=:detail,finished_at=clock_timestamp() WHERE id=:id"""),
                {"id": step["id"], "detail": STAGE_CODE_DETAILS["USER_DISABLED"]})
            finish_job(conn, job, "queued", "Checking remaining independently published sources.")
            return {}
        ref = tender["verified_reference"] or tender["official_id"]
        cache_key = (
            step["url"] + "#public-amendments-v2:" + ref if step["kind"] == "gem_status"
            else step["url"] + "#hll-v3:" + ref if step["kind"] == "hll_listing"
            else step["url"]
        )
        cache = None
        if step["kind"] == "gem_status" or step["kind"] in INSTITUTION_LISTINGS:
            if step["continuation"] is None:
                cache = conn.execute(text("""SELECT * FROM verification_source_cache WHERE cache_key=:key
                    AND checked_at>=clock_timestamp()-interval '10 minutes'"""),{"key":cache_key}).mappings().first()
        elif step["kind"] not in {"chamba_submission", *INDEPENDENT_STATUS} and job["action"] in {
            "retry_incomplete", "verify_closest", "resume_incomplete", "retry_failures", "reprocess_saved"
        }:
            cached_document = conn.execute(text("""SELECT d.digest,f.kind,d.imported_at FROM tender_documents d JOIN document_files f USING(digest)
                WHERE d.tender_id=:id AND d.source_url=:url AND d.provenance='official_retrieval'
                ORDER BY d.imported_at DESC LIMIT 1"""),{"id":tender["id"],"url":step["url"]}).mappings().first()
            if cached_document:
                body = read_protected_original(cached_document["digest"])
                if body is not None:
                    cache = {"body": body, "kind": cached_document["kind"], "checked_at": cached_document["imported_at"]}
            if job["action"] == "reprocess_saved" and (cache is None or cached_document["digest"] != step["digest"]):
                conn.execute(text("""UPDATE verification_steps SET state='failed',code='DOCUMENT_ERROR',detail=:detail,
                    finished_at=clock_timestamp() WHERE id=:id"""),
                    {"id":step["id"],"detail":f"Saved document replay {PARSER_VERSION}. Protected checksum could not be verified."})
                finish_job(conn,job,"queued","Continuing with the other protected originals.")
                return {}
        token = uuid4()
        host = urlsplit(step["url"]).netloc
        resource = None
        if cache is None:
            sources = observed_route_publishers(conn, tender["id"], [step["url"]])
            publisher = stage_publisher(step["kind"], step["url"], sources, tender["source_key"], tender["url"])
            if publisher in restricted_publishers(conn):
                conn.execute(text("""UPDATE verification_steps SET state='blocked',code='USER_DISABLED',
                    detail='This publisher requires manual access.',finished_at=clock_timestamp() WHERE id=:id"""),
                    {"id":step["id"]})
                finish_job(conn,job,"queued","Checking remaining independently published sources.")
                return {}
            try:
                page_key, unit_url, method = verification_operation(step["kind"], step["url"], ref, step["continuation"])
            except FetchError as exc:
                conn.execute(text("""UPDATE verification_steps SET state='failed',code=:code,
                    detail=:detail,finished_at=clock_timestamp() WHERE id=:id"""),
                    {"code": exc.error_code, "detail": str(exc), "id": step["id"]})
                finish_job(conn, job, "queued", "The HLL checkpoint could not be validated. Checking remaining sources.")
                return {}
            host = urlsplit(unit_url).netloc
            resource = {"host": host, "source_key": publisher or tender["source_key"],
                        "page_key": page_key, "url": unit_url, "method": method}
            conn.execute(text("INSERT INTO scan_hosts(host) VALUES(:host) ON CONFLICT DO NOTHING"),{"host":host})
            gate = conn.execute(text("""SELECT *,clock_timestamp() AS current_time FROM scan_hosts
                WHERE host=:host FOR UPDATE"""),{"host":host}).mappings().one()
            hold = gate["block_code"] or conn.scalar(text("SELECT " + VERIFICATION_HOLD), resource)
            if hold:
                conn.execute(text("""UPDATE verification_steps SET state='blocked',code=:code,
                    detail=:detail,finished_at=clock_timestamp() WHERE id=:id"""),
                    {"code":hold,"detail":f"Official request is on hold ({hold}).","id":step["id"]})
                finish_job(conn,job,"queued","Checking remaining official sources.")
                return {}
            until = max(filter(None,(gate["current_time"],gate["next_allowed"],
                min(gate["lease_until"],gate["current_time"]+timedelta(seconds=3)) if gate["lease_until"] else None)))
            if until>gate["current_time"]:
                finish_job(conn,job,"queued","Waiting for the official portal request interval.",
                           delay=max(1,(until-gate["current_time"]).total_seconds()))
                return {}
            conn.execute(text("""UPDATE scan_hosts SET lease_token=:token,lease_until=clock_timestamp()+interval '120 seconds'
                WHERE host=:host"""),{"host":host,"token":token})
        conn.execute(text("""UPDATE verification_jobs SET state='running',lease_token=:token,
            lease_until=clock_timestamp()+interval '150 seconds',started_at=coalesce(started_at,clock_timestamp()),
            reason=:detail WHERE id=:id"""),{"id":job["id"],"token":token,"detail":"Checking "+step["kind"].replace("_"," ")+". "})
        attempt = conn.scalar(text("""UPDATE verification_steps SET measured_attempts=measured_attempts+1
                                  WHERE id=:id RETURNING measured_attempts"""), {"id": step["id"]})
        return dict(job=job,tender=tender,step=step,token=token,host=host,cache=cache,cache_key=cache_key,
                    ref=ref,attempt=attempt,resource=resource)


def process_jammu_listing(conn, job, tender, url, notices, digest, at):
    reference = (tender["verified_reference"] or tender["official_id"]).upper()
    original_keys = set(conn.execute(text("""
        SELECT observation_key FROM source_observations
        WHERE tender_id=:tender AND source_key='aiims-jammu' AND listing_url=:url
          AND payload->>'kind' IN ('tender','quotation')
    """), {"tender": tender["id"], "url": url}).scalars())
    primaries = [notice for notice in notices if notice["kind"] in {"tender", "quotation"}
                 and (notice.get("reference") == reference
                      or not notice.get("reference") and notice["key"] in original_keys)]
    related = [notice for notice in notices if notice["kind"] == "supplemental" and notice.get("reference") == reference]
    if len({notice["url"] for notice in primaries}) > 1 or not (primaries or related):
        return "partial", "LISTING_UNCONFIRMED", "The AIIMS Jammu register did not establish one matching original or related publication."
    if primaries and job["action"] in {"verify", "verify_eligible", "retry_incomplete", "verify_closest"}:
        add_step(conn, job["id"], "document", primaries[0]["url"])
    for notice in related:
        add_step(conn, job["id"], "related", notice["url"])
    for notice in [*primaries, *related]:
        related_steps(conn, job, notice, url)
    evidence(conn, job, "corrigenda_listing", f"{len(related)} matching related entries", "AIIMS Jammu register",
             "Checked the exact matching published entries and scheduled their listed attachments.", url, digest, at)
    return "complete", None, "Matching AIIMS Jammu register entries and listed notices were checked."


def process_listing(conn, claim_data, tender, notices, digest, at):
    job,step = claim_data["job"],claim_data["step"]
    url,kind = step["url"],step["kind"]
    if kind == "jammu_listing":
        return process_jammu_listing(conn, job, tender, url, notices, digest, at)
    ref = (tender["verified_reference"] or tender["official_id"]).upper()
    matches = [n for n in notices if (n.get("reference") or "").upper() == ref]
    if kind in INSTITUTION_LISTINGS and (len(matches) != 1 or kind == "rishikesh_listing"):
        keys = set(conn.execute(text("""SELECT observation_key FROM source_observations
            WHERE tender_id=:id AND source_key=:source AND listing_url=:url"""),
            {"id":tender["id"],"source":INSTITUTION_LISTINGS[kind],"url":url}).scalars())
        matches = [n for n in notices if n.get("key") in keys]
    if len(matches)!=1:
        if kind == "gem_status":
            clear_unconfirmed_open(conn, tender)
        return "partial","LISTING_UNCONFIRMED","Exact candidate was absent or ambiguous on this listing. Status remains unverified."
    notice=matches[0]
    if kind in INSTITUTION_LISTINGS:
        related_steps(conn,job,notice,url)
        if job["action"] in {"verify","verify_eligible","retry_incomplete","verify_closest"}:
            add_step(conn,job["id"],"document",notice.get("url"))
        extension=notice.get("listed_extension_date")
        fresh_day=extension or notice.get("listed_end_date")
        if fresh_day:
            evidence(conn,job,"listing_effective_date",fresh_day,"Institution tender row",
                     f"Published {'extended' if extension else 'closing'} date {fresh_day}",url,digest,at)
        links=notice.get("linked_notices") or []
        total = len(links) + notice.get("unreviewed_related_count", 0)
        evidence(conn,job,"corrigenda_listing",f"{total} linked notices","Institution tender row",
                 f"The matching public row lists {total} related notice(s).",url,digest,at)
        return "complete",None,"Matching institutional row and its linked notices were checked."
    if tender["source_key"] == "hll" and job["action"] in {"verify", "verify_eligible", "retry_incomplete", "verify_closest"}:
        add_step(conn, job["id"], "document", notice.get("url"))
    # Compare the clock shown in the public UI with the IST original. The form renders
    # this sort field's UTC digits directly rather than applying a timezone conversion.
    evidence(conn,job,"ongoing_listing",ref,"GeM ongoing bids search",
             f"Exact issuer ID {ref} appeared under the official ongoing-bids filter.",url,digest,at)
    date_value=notice.get("source_end_timestamp")
    if date_value:
        evidence(conn,job,"listing_end_timestamp",date_value,"GeM ongoing bids search",
                 f"The listing supplied final_end_date_sort {date_value}.",url,digest,at)
    try:
        sort_value = datetime.fromisoformat(date_value) if date_value else None
    except (TypeError, ValueError):
        sort_value = None
    displayed = sort_value.astimezone(timezone.utc).replace(tzinfo=IST) if sort_value and sort_value.tzinfo else None
    if displayed:
        evidence(conn,job,"listing_displayed_deadline",displayed.isoformat(),"GeM ongoing bids search",
                 "Closing date and clock digits rendered by the public form, compared in India Standard Time.",url,digest,at)
    amendment = notice.get("gem_amendment")
    if notice.get("gem_bid_type") and amendment is None:
        clear_unconfirmed_open(conn, tender)
        return "partial", "UNSUPPORTED_ROUTE", "This GeM bid type needs a manual amendment check."
    if amendment:
        amendment_url, amendment_hash = amendment["url"], amendment["digest"]
        location = "GeM public corrigendum"
        if amendment["state"] in {"extension", "extension_with_material_review"}:
            for entry in reversed(amendment.get("history", [])):
                if not publication_stamp({"value": entry["issued"]}):
                    clear_unconfirmed_open(conn, tender)
                    return "partial", "AMENDMENT_DEADLINE_UNVERIFIED", "A published amendment could not be dated in effect."
                if entry["kind"] == "material":
                    evidence(conn, job, "published_material_amendment", entry["issued"], location,
                             "A dated downloadable corrigendum is listed. Its terms require separate review.", amendment_url, amendment_hash, at)
                    continue
                evidence(conn, job, "published_deadline_revision", entry["closing"], location,
                         f"Updated {entry['issued']} IST. Closing time is the submission deadline.", amendment_url, amendment_hash, at)
                if entry.get("opening"):
                    evidence(conn, job, "published_opening_revision", entry["opening"], location,
                             f"Updated {entry['issued']} IST. Opening time is a separate event.", amendment_url, amendment_hash, at)
            closing = {"value": amendment["closing"], "location": location}
            issued = {"value": amendment["issued"], "location": location}
            _, amended = indian_deadline(closing["value"])
            if not amended or amended != displayed or not publication_stamp(issued):
                clear_unconfirmed_open(conn, tender)
                mark_conflict(conn, job, "GeM's published corrigendum and its ongoing listing disagree.",
                              amendment_url, amendment_hash)
                return "partial", "AMENDMENT_DEADLINE_UNVERIFIED", "The listed and amended closing times do not agree."
            if not explicit_deadline(conn, job, tender, closing, amendment_url, amendment_hash, issued):
                clear_unconfirmed_open(conn, tender)
                return "partial", "AMENDMENT_DEADLINE_UNVERIFIED", "The amendment chronology could not be established."
            if amendment.get("opening"):
                evidence(conn,job,"revised_opening",amendment["opening"],location,
                         "Opening time published separately from the submission deadline.",amendment_url,amendment_hash,at)
            tender = lock_tender(conn, job["tender_id"])
        evidence(conn,job,"gem_corrigendum_result",amendment["state"],location,
                 "The public action confirmed the available corrigendum information for this exact issuer ID.",
                 amendment_url,amendment_hash,at)
        if amendment["state"] == "extension_with_material_review":
            evidence(conn, job, "gem_corrigendum_pending", "Unresolved", location,
                     "The published submission extension matches the ongoing listing. Material terms still require review.",
                     amendment.get("details_url") or amendment_url, amendment_hash, at)
            clear_unconfirmed_open(conn, tender)
            if not tender["manual_legal"] and tender["auto_verification_conflict"]:
                conn.execute(text("""UPDATE tenders SET auto_verification_conflict=EXISTS (
                    SELECT FROM verification_evidence e WHERE e.tender_id=:id AND e.field='conflict'
                        AND (e.value<>:resolved OR e.source_url<>:url)) WHERE id=:id"""),
                    {"id": tender["id"], "resolved": GEM_DEADLINE_CONFLICT, "url": url})
            return "partial", "MATERIAL_AMENDMENT_REVIEW", "Submission deadline corroborated. The dated technical or commercial amendment remains under review."
    if not tender["deadline"] or displayed != tender["deadline"]:
        clear_unconfirmed_open(conn, tender)
        if tender["deadline"] and displayed:
            mark_conflict(conn,job,GEM_DEADLINE_CONFLICT,url,digest)
        return "partial","EFFECTIVE_TIME_UNCONFIRMED","The original exact closing instant was not corroborated by the ongoing listing."
    if ((not tender["manual_legal"] or tender["manual_status"] == "open")
            and tender["procurement_status"] not in {"withdrawn","cancelled","closed"}
            and (not tender["manual_checked_at"] or at >= tender["manual_checked_at"])):
        conn.execute(text("""UPDATE tenders SET procurement_status='open',verification_at=greatest(verification_at,:at),
            auto_verification_conflict=auto_verification_conflict AND EXISTS (
                SELECT FROM verification_evidence e WHERE e.tender_id=:id AND e.field='conflict'
                    AND (e.value<>:resolved OR e.source_url<>:url)) WHERE id=:id"""),
                     {"id":tender["id"],"at":at,"resolved":GEM_DEADLINE_CONFLICT,"url":url})
    return "complete",None,"Current ongoing status and exact closing instant matched the official bid."


def run_one_verification():
    task=claim()
    if task is None:
        return False
    if not task:
        return True
    with measure_job("verification_step", f"{task['job']['id']}:{task['step']['id']}",
                     task["tender"]["source_key"], task["attempt"]):
        return process_verification_task(task)


def persist_independent_status(conn, job, tender, kind, notices, at):
    reference = tender["verified_reference"] or tender["official_id"]
    if len(notices) != 1 or notices[0].get("reference") != reference:
        return "partial", "LISTING_UNCONFIRMED", "No unique matching result was shown on the exact official status route."
    notice = notices[0]
    if kind == "gem_cancellation":
        return persist_cancellation(conn, job, tender, notice, at)
    matching_original = conn.scalar(text("""
        SELECT EXISTS(SELECT FROM tender_documents d JOIN document_files f USING(digest)
            WHERE d.tender_id=:id AND d.source_url=:url AND d.provenance='official_retrieval'
              AND f.findings #>> '{fields,bid_reference,value}'=:reference
              AND (CAST(:parent AS text) IS NULL OR f.findings #>> '{fields,ra_parent_bid_reference,value}'=:parent))
    """), {"id": tender["id"], "url": notice["url"], "reference": reference,
            "parent": notice.get("parent_reference")})
    if not matching_original or (kind == "ra_status" and not notice.get("parent_reference")):
        return "partial", "IDENTITY_UNCONFIRMED", "The official result needs the matching protected original and parent reference."
    for field in notice["legal_evidence"]:
        evidence(conn, job, field["field"], field["value"], field["location"], field["excerpt"],
                 field["url"], field["digest"], at)
    if kind == "gte_status":
        return "partial", "AMENDMENT_REVIEW", "The GTE ongoing listing is verified. Independent amendment, cancellation and withdrawal evidence remains incomplete."
    return "complete", None, "The official result, printed reverse-auction status and matching parent were saved."


def persist_cancellation(conn, job, tender, notice, at):
    if (notice["reference"] != SKIMS_REFERENCE or notice.get("url") != SKIMS_ORIGINAL
            or not any(row["tender_id"] == tender["id"] and row["payload"]["listing_notice_id"] == "10719"
                       for row in skims_archive(conn))):
        return "partial", "IDENTITY_UNCONFIRMED", "The cancellation does not match the archived SKIMS notice and GeM bid."
    digest = conn.scalar(text("""
        SELECT d.digest FROM tender_documents d JOIN document_files f USING(digest)
        WHERE d.tender_id=:tender AND d.source_url=:url AND d.provenance='official_retrieval'
            AND f.findings #>> '{fields,bid_reference,value}'=:ref ORDER BY d.imported_at DESC LIMIT 1
    """), {"tender": tender["id"], "url": SKIMS_ORIGINAL, "ref": SKIMS_REFERENCE})
    if not digest or read_protected_original(digest) is None:
        return "partial", "IDENTITY_UNCONFIRMED", "The cancellation needs the checksum-verified matching GeM original."
    field = next((entry for entry in notice.get("legal_evidence", ()) if entry["field"] == "gem_cancelled_status"
                  and entry["value"] == "Bid Cancelled" and entry["url"] == gem.LISTING), None)
    if not field:
        return "partial", "LISTING_UNCONFIRMED", "The official exact search did not establish Bid Cancelled."
    evidence(conn, job, field["field"], field["value"], field["location"], field["excerpt"], field["url"], field["digest"], at)
    if ((tender["manual_legal"] and tender["manual_status"] != "cancelled")
            or tender["procurement_status"] in {"closed", "withdrawn"}
            or tender["verification_at"] and tender["verification_at"] > at):
        mark_conflict(conn, job, "The exact cancelled-bid result conflicts with an existing legal decision.", gem.LISTING, field["digest"])
        return "partial", "FIELD_CONFLICT", "Review the exact GeM cancellation against the existing decision."
    evidence(conn, job, "effective_terminal_status", "cancelled", field["location"], field["excerpt"], gem.LISTING, field["digest"], at)
    conn.execute(text("UPDATE tenders SET procurement_status='cancelled',verification_at=:at WHERE id=:id"),
                 {"at": at, "id": tender["id"]})
    return "complete", None, "GeM confirmed the cancellation against the protected bid original."


def process_verification_task(task):
    job,step,cache=task["job"],task["step"],task["cache"]
    initial_tender = task["tender"]
    digest=None
    failure=None
    result=None
    continuation = None
    reviewed_replay = postcode_replay = package_delivery_replay = False
    listing=step["kind"] == "gem_status" or step["kind"] in INSTITUTION_LISTINGS
    chamba_window = step["kind"] == "chamba_submission"
    independent_status = step["kind"] in INDEPENDENT_STATUS
    at=datetime.now(timezone.utc)
    try:
        if chamba_window:
            if step["url"] != CHAMBA_LISTING or task["ref"] != CHAMBA_REFERENCE:
                raise FetchError("UNSUPPORTED_ROUTE", "The exact Chamba procurement reference or route changed.")
            window = fetch_chamba_submission_window()
            digest, at = window["digest"], window["observed_at"]
        elif independent_status:
            if step["url"] != INDEPENDENT_STATUS[step["kind"]]:
                raise FetchError("UNSUPPORTED_ROUTE", "The independent official status route changed.")
            with measure("legal_verification"):
                if step["kind"] == "gte_status":
                    data, digest = check_gte_ongoing(task["ref"])
                elif step["kind"] == "gem_cancellation":
                    data, digest = check_cancellation(task["ref"])
                else:
                    data, digest = check_auction_result(task["ref"])
        elif listing:
            if cache:
                data,digest,at=cache["payload"],cache["digest"],cache["checked_at"]
            elif step["kind"] == "hll_listing":
                # The first page may predate a concurrent listing change. Do not
                # present the last detail's timestamp as a fresh whole-list check.
                progress = advance_hll_listing(step["url"], task["ref"], step["continuation"])
                if step["continuation"]:
                    at = datetime.fromisoformat(step["continuation"]["started_at"])
                if progress.result is not None and progress.continuation is None:
                    data, digest = progress.result
                elif progress.result is None and progress.continuation is not None:
                    next_unit = hll_lookup_unit(step["url"], task["ref"], progress.continuation)
                    if next_unit == hll_lookup_unit(step["url"], task["ref"], step["continuation"]):
                        raise FetchError("LISTING_UNCONFIRMED", "HLL returned a repeated listing checkpoint.")
                    continuation = progress.continuation
                else:
                    raise FetchError("LISTING_UNCONFIRMED", "The HLL lookup did not return a single valid result.")
            else:
                data,digest=fetch_listing(step["kind"],step["url"],task["ref"])
        else:
            if cache:
                blob,kind,at=cache["body"],cache["kind"],cache["checked_at"]
            else:
                if not document_space_available(MAX_DOCUMENT_BYTES):
                    raise FetchError("LOW_DISK_SPACE", "The disk threshold paused the official document download.")
                with measure("document_retrieval") as stage:
                    blob,kind=retrieve_document(step["url"])
                    stage["byte_length"] = len(blob)
            digest=sha256(blob).hexdigest()
            # Reviewed fields are bound again to source, listing, URL and hash at
            # persistence. Reuse the existing extraction instead of re-OCRing it.
            reviewed_replay = bool(
                job["action"] == "reprocess_saved" and kind == "pdf"
                and matching_reviewed_original(initial_tender, step, digest)
            )
            review_postcode = (job["action"] == "reprocess_saved" and kind == "pdf"
                               and step["kind"] == "document" and step["url"] == initial_tender["url"]
                               and initial_tender["source_key"] in {"gem", "hites"})
            package_delivery_replay = (
                job["action"] == "reprocess_saved" and kind == "pdf" and step["kind"] == "document"
                and step["url"] == initial_tender["url"] and initial_tender["source_key"] in {"gem", "gem-global"}
                and REVIEWED_GEM_DELIVERY.get(initial_tender["official_id"]) == digest
                and initial_tender["verified_reference"] in {None, initial_tender["official_id"]}
            )
            checked_machinery = (
                kind == "pdf" and initial_tender["source_key"] == "jkmscl"
                and step["kind"] == "document" and step["url"] == initial_tender["url"]
                and MACHINERY_EXTRACTION_REVIEWS.get(initial_tender["official_id"]) == digest
            )
            with database_engine().connect() as conn:
                findings = conn.scalar(text("SELECT findings FROM document_files WHERE digest=:digest"),
                                       {"digest": digest})
            if review_postcode and findings:
                updated = apply_reviewed_postcodes(findings)
                postcode_replay = updated is not findings
                findings = updated
            if (findings and findings.get("parser_version") != PARSER_VERSION
                    and not (reviewed_replay and initial_tender["source_key"] != "hites"
                             or postcode_replay or package_delivery_replay)):
                findings = None
            needs_machinery_review = checked_machinery and not (findings or {}).get("reviewed_jkmscl_machinery")
            if (needs_machinery_review or not findings or not (postcode_replay or package_delivery_replay) and any(
                "failed" in note.lower() or note.startswith("OCR was paused") for note in findings.get("notes",[])
            )):
                try:
                    findings=extract_document(blob,kind,allow_ocr=not (reviewed_replay or checked_machinery or package_delivery_replay)
                                              and document_space_available())
                    if checked_machinery and findings.get("items"):
                        findings["reviewed_jkmscl_machinery"] = True
                except Exception:
                    findings={"items":[],"fields":{},"notes":["Extraction failed. Review the protected official original."],
                              "parser_version":PARSER_VERSION}
    except FetchError as exc:
        failure=exc
    except (ValueError, OSError, UnicodeError):
        failure=FetchError("DOCUMENT_ERROR","Official content could not be read or parsed.")
    except Exception:
        log.exception("Unexpected verification lookup error for job %s",job["id"])
        failure=FetchError("VERIFICATION_ERROR","The verification stage failed unexpectedly.")
    with measure("database_persistence") as persistence, database_engine().begin() as conn:
        owned=conn.scalar(text("""SELECT 1 FROM verification_jobs WHERE id=:id AND state='running'
            AND lease_token=:token AND lease_until>clock_timestamp() FOR UPDATE"""),{"id":job["id"],"token":task["token"]})
        if not owned:
            persistence["success"] = False
            return True
        blocked={"CAPTCHA_REQUIRED","ACCESS_DENIED","AUTH_REQUIRED","ROBOTS_DISALLOWED"}
        if not cache:
            scoped = failure and is_route_hold(failure.error_code, failure.http_status) and not getattr(
                failure, "host_restriction", False)
            if scoped:
                record_resource_hold(conn, **task["resource"], token=task["token"], code=failure.error_code,
                                     retry_after=failure.retry_after_seconds)
            delay = max(2 if not failure or scoped or failure.error_code == "LOW_DISK_SPACE" else 15,
                        (failure.retry_after_seconds or 0) if failure else 0)
            released = conn.execute(text("""UPDATE scan_hosts SET lease_token=NULL,lease_until=NULL,
                next_allowed=greatest(next_allowed,clock_timestamp()+:delay),block_code=coalesce(block_code,:block)
                WHERE host=:host AND lease_token=:token AND lease_until>clock_timestamp()"""),
                {"host":task["host"],"token":task["token"],
                    "delay":timedelta(seconds=delay),
                    "block":failure.error_code if failure and failure.error_code in blocked and not scoped else None})
            if released.rowcount != 1:
                persistence["success"] = False
                return True
        tender=lock_tender(conn,job["tender_id"])
        if failure:
            if isinstance(failure, AmendmentLookupError):
                evidence(conn,job,"gem_corrigendum_pending","Unresolved", "GeM public corrigendum",
                         "The exact public bid reports a corrigendum whose contents still need verification.",
                         failure.details_url,failure.details_digest,at)
                clear_unconfirmed_open(conn, tender)
            state = "blocked" if failure.error_code in blocked or failure.error_code in {"RATE_LIMITED", "LOW_DISK_SPACE"} else (
                "partial" if failure.error_code == "AMENDMENT_REVIEW" else "failed")
            result=(state,failure.error_code,str(failure))
        elif tender["review_state"]=="excluded" or not tender["automatic_record"]:
            result=("excluded","EXCLUDED","Tender or institution excluded from automatic processing.")
        elif step["kind"] == "hll_listing" and task["ref"] != (tender["verified_reference"] or tender["official_id"]):
            result = ("partial", "IDENTITY_MISMATCH", "The tender reference changed during the HLL lookup.")
        elif continuation is not None:
            # No cache, evidence, status, or follow-up is published by this
            # transaction. A crash preserves either the old or the new cursor.
            saved = conn.execute(text("""
                UPDATE verification_steps s SET continuation=CAST(:checkpoint AS jsonb),
                    code=NULL, detail='HLL register progress saved. Further pages or details remain.'
                FROM verification_jobs j
                WHERE s.job_id=j.id AND j.id=:job AND s.id=:id AND s.kind='hll_listing' AND s.state='queued'
                  AND j.lease_token=:token AND j.lease_until>clock_timestamp() AND j.state='running'
                  AND s.continuation IS NOT DISTINCT FROM CAST(:previous AS jsonb)
            """), {"job": job["id"], "id": step["id"], "token": task["token"],
                   "previous": json.dumps(step["continuation"]) if step["continuation"] is not None else None,
                   "checkpoint": json.dumps(continuation, allow_nan=False)})
            if saved.rowcount == 1:
                finish_job(conn, job, "queued", "HLL progress saved. Waiting for the next register or detail request.")
            else:
                persistence["success"] = False
            return True
        else:
            try:
                with conn.begin_nested():
                    if chamba_window:
                        recorded = record_submission_window(
                            conn, tender, reference=window["reference"], opens_at=window["opens_at"],
                            closes_at=window["closes_at"], observed_at=at, source_url=CHAMBA_LISTING,
                            digest=digest, location="Official tender detail — Critical Dates")
                        result = ("complete", None, "Official Chamba submission dates saved. The bid original and current legal status need separate evidence.") if recorded else (
                            "partial", "FIELD_CONFLICT", "The official Chamba submission dates could not be matched to this record.")
                    elif independent_status:
                        result = persist_independent_status(conn, job, tender, step["kind"], data, at)
                    elif listing:
                        if not cache:
                            conn.execute(text("""INSERT INTO verification_source_cache(cache_key,checked_at,payload,digest)
                                VALUES (:key,:at,CAST(:payload AS jsonb),:digest) ON CONFLICT(cache_key)
                                DO UPDATE SET payload=excluded.payload,digest=excluded.digest,checked_at=excluded.checked_at
                                WHERE verification_source_cache.checked_at<=excluded.checked_at"""),
                                {"key":task["cache_key"],"at":at,"payload":json.dumps(data),"digest":digest})
                        result=process_listing(conn,task,tender,data,digest,at)
                    else:
                        result=persist_document(conn,job,tender,step,blob,kind,digest,findings,schedule_related=add_step,observed_at=at)
            except HTTPException as exc:
                result=("blocked",f"LOCAL_HTTP_{exc.status_code}",str(exc.detail))
            except (SQLAlchemyError,OSError):
                log.exception("Could not persist verification for job %s",job["id"])
                persistence["success"] = False
                result=("failed","PERSISTENCE_ERROR","Could not save this stage's official evidence.")
            except Exception:
                log.exception("Could not interpret verification evidence for job %s",job["id"])
                persistence["success"] = False
                result=("failed","VERIFICATION_ERROR","The verification stage failed unexpectedly.")
        state,code,reason=result
        if job["action"] == "reprocess_saved":
            if reviewed_replay:
                reason = f"{REVIEWED_REPLAY_VERSION}. {reason}"
            reason = f"Saved document replay {PARSER_VERSION}. {reason}"
            if package_delivery_replay:
                reason = f"Reviewed delivery replay. {reason}"
            elif postcode_replay:
                reason = f"Official postcode replay. {reason}"
        elif cache and not listing and state == "complete" and step["kind"] == "document":
            reason = "Reused previously verified original."
        if (step["kind"] == "hll_listing" and failure and code in {
            "NETWORK_ERROR", "TIMEOUT", "RATE_LIMITED", "SOURCE_UNAVAILABLE",
        } and task["attempt"] <= len((step["continuation"] or {}).get("fingerprints", [])) + 2):
            # Bound repeat attempts independently of the number of successful pages.
            finish_job(conn, job, "queued", "Waiting to retry the unfinished HLL request.", code, delay=delay)
            return True
        conn.execute(text("""UPDATE verification_steps SET state=:state,code=:code,detail=:reason,
            continuation=CASE WHEN :state='complete' THEN NULL ELSE continuation END,
            digest=:digest,evidence_checked_at=:at,finished_at=clock_timestamp() WHERE id=:id"""),
            {"state":state,"code":code,"reason":reason,"digest":digest,"at":at,"id":step["id"]})
        if state=="excluded":
            if code == "INSTITUTION_EXCLUDED":
                clear_unconfirmed_open(conn, tender)
            finish_job(conn,job,"blocked",reason,code)
        elif conn.scalar(text("SELECT 1 FROM verification_steps WHERE job_id=:id AND state='queued' LIMIT 1"),{"id":job["id"]}):
            finish_job(conn,job,"queued",reason,code)
        else:
            finish_checks(conn,job,lock_tender(conn,job["tender_id"]))
    return True
