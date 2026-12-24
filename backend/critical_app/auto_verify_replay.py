"""Eligibility and reviewed delivery updates for saved-document replay."""

import json

from sqlalchemy import text

from critical_app.adapters.aiims_jammu import JAMMU_RECORD_ENABLED
from critical_app.delivery_geography import REVIEWED_DELIVERY_PINS
from critical_app.document_extract import PARSER_VERSION, delivery_record
from critical_app.reviewed_gem_packages import REVIEWED_GEM_DELIVERY
from critical_app.reviewed_originals import REVIEWED_ORIGINALS


REVIEWED_REPLAY_VERSION = "reviewed-originals-1"
PARSER_REPLAY = "Reprocess this protected original with the current parser."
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


def queue_saved_originals(conn, *, limit):
    """Pin one stale, current original per tender. Leave amendments and manual reviews alone."""
    if limit <= 0:
        return {"eligible": 0, "queued": 0}
    conn.execute(text("SELECT pg_advisory_xact_lock(712054303)"))
    row = conn.execute(text(f"""
        WITH eligible AS MATERIALIZED (
            SELECT DISTINCT ON (t.id) t.id,t.deadline,d.source_url,d.digest
            FROM tenders t JOIN tender_documents d ON d.tender_id=t.id
            JOIN document_files f USING(digest)
            WHERE t.review_state<>'excluded' AND {JAMMU_RECORD_ENABLED}
              AND d.provenance='official_retrieval' AND d.manual_amendment_at IS NULL
              AND d.source_url IS NOT NULL AND f.findings->>'parser_version' IS DISTINCT FROM :version
              AND NOT EXISTS (SELECT FROM manual_review_decisions m WHERE m.tender_id=t.id)
              AND NOT EXISTS (SELECT FROM tender_verifications v WHERE v.tender_id=t.id)
              AND NOT EXISTS (SELECT FROM attachment_inspections a WHERE a.url=d.source_url AND a.digest=d.digest)
              AND NOT EXISTS (SELECT FROM tender_documents newer WHERE newer.tender_id=t.id
                  AND newer.source_url=d.source_url AND newer.provenance='official_retrieval'
                  AND newer.digest<>d.digest AND newer.imported_at>=d.imported_at)
              AND NOT EXISTS (SELECT FROM verification_jobs j WHERE j.tender_id=t.id AND j.state IN ('queued','running'))
              AND NOT EXISTS (SELECT FROM verification_jobs j JOIN verification_steps s ON s.job_id=j.id
                  WHERE j.tender_id=t.id AND s.url=d.source_url AND (
                      s.kind='related' OR (j.action='reprocess_saved' AND s.digest=d.digest
                          AND position(:stamp in s.detail)>0)))
            ORDER BY t.id,(d.source_url=t.url) DESC,d.imported_at DESC,d.id
        ), queued AS (
            INSERT INTO verification_jobs(tender_id,action,initialized,reason)
            SELECT id,'reprocess_saved',true,'Waiting to reprocess the checksum-protected original.'
            FROM eligible ORDER BY (deadline>now()) DESC NULLS LAST,deadline NULLS LAST,id
            LIMIT :limit ON CONFLICT DO NOTHING RETURNING id,tender_id
        ), steps AS (
            INSERT INTO verification_steps(job_id,kind,url,digest,detail)
            SELECT q.id,'document',e.source_url,e.digest,:detail FROM queued q JOIN eligible e ON e.id=q.tender_id
            RETURNING id
        )
        SELECT (SELECT count(*) FROM eligible) AS eligible,(SELECT count(*) FROM steps) AS queued
    """), {"limit": min(limit, 250), "version": PARSER_VERSION, "detail": PARSER_REPLAY,
           "stamp": f"Saved document replay {PARSER_VERSION}."}).mappings().one()
    return dict(row)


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
