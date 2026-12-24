"""Queue attachment recovery and reconcile copies of retained originals."""

import csv

from sqlalchemy import text

from critical_app.adapters.aiims_jammu import JAMMU_RECORD_ENABLED
from critical_app.attachment_access import reviewed_buyer_file
from critical_app.attachment_ocr import BILINGUAL_OCR_RECOVERY_VERSION, OCR_RECOVERY_VERSION, bilingual_ocr_ready
from critical_app.attachment_routes import FULFILMENT
from critical_app.document_extract import PARSER_VERSION
from critical_app.documents import document_space_available, read_protected_original
from critical_app.hll_hp_delivery import HLL_HP_ATC, HLL_HP_ATC_URL, HLL_HP_ORIGINAL


BOQ_RECOVERY_VERSION = "boq-variants-2"
ACCESS_RECOVERY_VERSION = "buyer-file-formats-1"
WORD_RECOVERY_VERSION = "buyer-word-body-2"
HLL_ATC_RECOVERY_VERSION = "hll-atc-link-1"
SHEET_RECOVERY_VERSION = f"attachment-sheet-1:{PARSER_VERSION}"
MANUAL_REPLAY_VERSION = f"extracted-manual-1:{PARSER_VERSION}:{OCR_RECOVERY_VERSION}"
MANUAL_REPLAY_BATCH = 48
MANUAL_REPLAY_FILE = "a.digest IS NOT NULL AND a.extraction_state='extracted' AND a.kind IN ('pdf','docx','csv','xls','xlsx')"
RETAINED_ATTACHMENT_REVIEW = """
    a.duplicate_of IS NULL AND a.outcome IS DISTINCT FROM 'confirmed_unrelated'
    AND a.outcome IS DISTINCT FROM 'previously_processed_duplicate'
"""
OFFICIAL_PARENT_EVIDENCE = f"""
    d.provenance='official_retrieval' AND d.source_url IS NOT NULL
    AND (nullif(f.findings #>> '{{fields,bid_reference,value}}','') IS NULL
         OR upper(f.findings #>> '{{fields,bid_reference,value}}')=upper(coalesce(t.verified_reference,t.official_id)))
    AND NOT coalesce(f.findings->'notes' @> '["Conflicting values for bid_reference in the same document."]',false)
    AND t.review_state<>'excluded' AND {JAMMU_RECORD_ENABLED}
"""
MANUAL_REPLAY_JOINS = """
    JOIN document_files stored ON stored.digest=a.digest AND stored.kind=a.kind
    LEFT JOIN LATERAL (
        SELECT r.id,r.action,r.digest,r.parent_document_id
        FROM attachment_review_decisions r WHERE r.attachment_id=a.id ORDER BY r.id DESC LIMIT 1
    ) decision ON true
"""
ATTRIBUTABLE_MANUAL_REVIEW = f"""
    {MANUAL_REPLAY_FILE} AND {RETAINED_ATTACHMENT_REVIEW}
    AND (decision.id IS NULL OR (decision.action='confirm_match' AND decision.digest=a.digest
         AND decision.parent_document_id IS NOT NULL))
    AND EXISTS (
        SELECT FROM attachment_parents p JOIN tender_documents d ON d.id=p.parent_document_id
        JOIN document_files f ON f.digest=d.digest JOIN tenders t ON t.id=d.tender_id
        WHERE p.attachment_id=a.id AND {OFFICIAL_PARENT_EVIDENCE}
          AND (decision.id IS NULL OR p.parent_document_id=decision.parent_document_id)
        HAVING count(DISTINCT t.id)=1 AND bool_or(a.retrieval_state='downloaded' OR EXISTS (
            SELECT FROM tender_documents original WHERE original.tender_id=t.id AND original.digest=a.digest
              AND original.source_url=a.url AND original.provenance='official_retrieval'
        ))
    )
"""
LOCAL_OCR_RECOVERY_ELIGIBILITY = """
    a.state='manual' AND a.digest IS NOT NULL AND a.kind='pdf' AND a.extraction_state='ocr_required'
    AND a.recovery_method IS DISTINCT FROM :ocr
    AND coalesce((SELECT d.action='confirm_match' AND d.digest=a.digest FROM attachment_review_decisions d
                  WHERE d.attachment_id=a.id ORDER BY d.id DESC LIMIT 1),true)
"""


def queue_attributable_manual(conn, *, limit: int) -> int:
    """Queue extracted files with one attributable official parent tender."""
    if limit <= 0:
        return 0
    return conn.execute(text(f"""
        WITH candidates AS (
            SELECT a.id FROM attachment_inspections a {MANUAL_REPLAY_JOINS}
            WHERE a.state='manual' AND a.recovery_method IS DISTINCT FROM :version AND {ATTRIBUTABLE_MANUAL_REVIEW}
            ORDER BY a.priority DESC,a.id LIMIT :limit FOR UPDATE OF a SKIP LOCKED
        )
        UPDATE attachment_inspections a
        SET state='queued', recovery_method=:version, updated_at=clock_timestamp(),
            detail='Waiting to reprocess the checksum-protected local copy.'
        FROM candidates WHERE a.id=candidates.id
    """), {"version": MANUAL_REPLAY_VERSION, "limit": limit}).rowcount


def queue_extracted_manual(conn):
    return queue_attributable_manual(conn, limit=MANUAL_REPLAY_BATCH)


def local_ocr_recovery_ready():
    return document_space_available() and bilingual_ocr_ready()


def queue_local_ocr_recovery(conn, *, limit=10) -> int:
    """Queue protected PDFs for a bounded bilingual pass when both models load."""
    if limit <= 0 or not local_ocr_recovery_ready():
        return 0
    return conn.execute(text(f"""
        WITH candidates AS (
            SELECT a.id FROM attachment_inspections a JOIN document_files f ON f.digest=a.digest AND f.kind=a.kind
            WHERE {LOCAL_OCR_RECOVERY_ELIGIBILITY}
              AND {RETAINED_ATTACHMENT_REVIEW}
            ORDER BY a.priority DESC,a.id LIMIT :limit FOR UPDATE OF a SKIP LOCKED
        )
        UPDATE attachment_inspections a SET state='queued',recovery_method=:ocr,updated_at=clock_timestamp(),
            detail='Waiting to read the checksum-protected PDF with English and Hindi OCR.'
        FROM candidates WHERE a.id=candidates.id
    """), {"ocr": BILINGUAL_OCR_RECOVERY_VERSION, "limit": limit}).rowcount


def queue_supported_recovery(conn, *, extract_linked_document):
    link_official_corrigendum_copies(conn)
    queued = conn.execute(text(f"""
        UPDATE attachment_inspections a SET state='queued',recovery_method=:ocr,updated_at=clock_timestamp()
        WHERE {LOCAL_OCR_RECOVERY_ELIGIBILITY} AND a.recovery_method IS DISTINCT FROM :bilingual
    """), {"ocr": OCR_RECOVERY_VERSION, "bilingual": BILINGUAL_OCR_RECOVERY_VERSION}).rowcount
    queued += conn.execute(text("""
        UPDATE attachment_inspections SET state='queued',recovery_method=:word,updated_at=clock_timestamp()
        WHERE state='failed' AND last_error='DOCUMENT_PARSE_ERROR' AND kind='docx' AND digest IS NOT NULL
          AND recovery_method=:previous
    """), {"word": WORD_RECOVERY_VERSION, "previous": ACCESS_RECOVERY_VERSION}).rowcount
    queued += conn.execute(text("""
        UPDATE attachment_inspections a SET state='queued',recovery_method=:sheet,updated_at=clock_timestamp()
        FROM document_files f
        WHERE a.digest=f.digest AND a.state='manual' AND a.kind IN ('csv','xls','xlsx')
          AND a.recovery_method IS DISTINCT FROM :sheet
          AND f.findings #>> '{sheet_coverage,resumable}'='true'
    """), {"sheet": SHEET_RECOVERY_VERSION}).rowcount
    queued += conn.execute(text("""
        UPDATE attachment_inspections a SET state='queued',recovery_method=:method,updated_at=clock_timestamp()
        WHERE a.state='manual' AND a.url=:url AND a.digest=:digest AND a.retrieval_state='downloaded'
          AND a.recovery_method IS DISTINCT FROM :method
          AND EXISTS (
              SELECT FROM attachment_parents p JOIN tender_documents d ON d.id=p.parent_document_id
              JOIN tenders t ON t.id=d.tender_id
              WHERE p.attachment_id=a.id AND d.digest=:original AND d.provenance='official_retrieval'
                AND t.source_key='hll' AND t.review_state<>'excluded'
          )
    """), {"method": HLL_ATC_RECOVERY_VERSION, "url": HLL_HP_ATC_URL,
           "digest": HLL_HP_ATC, "original": HLL_HP_ORIGINAL}).rowcount
    reviewed = conn.execute(text("""
        SELECT a.id,a.url,a.digest,a.role,a.kind FROM attachment_inspections a
        WHERE (a.state='manual' AND a.recovery_method IS NULL AND (
           (a.digest IS NULL AND a.host=:host AND a.attempts=0) OR a.role='boq_line_items'))
           OR (a.role='boq_line_items' AND a.recovery_method='boq-variants-1'
               AND a.state='processed' AND a.outcome='successfully_processed')
        ORDER BY a.priority DESC,a.id FOR UPDATE OF a SKIP LOCKED
    """), {"host": FULFILMENT}).mappings().all()
    for row in reviewed:
        if row["digest"]:
            original = read_protected_original(row["digest"])
            try:
                if not original or not extract_linked_document(original, row)["items"]:
                    continue
            except (ValueError, UnicodeError, csv.Error):
                continue
            queued += conn.execute(text("""
                UPDATE attachment_inspections SET state='queued',recovery_method=:method,updated_at=clock_timestamp()
                WHERE id=:id
            """), {"id": row["id"], "method": BOQ_RECOVERY_VERSION}).rowcount
            continue
        matched = reviewed_buyer_file(row["url"])
        if not matched:
            continue
        queued += conn.execute(text(f"""
            UPDATE attachment_inspections a SET state='queued',recovery_method=:method,kind=:kind,
                access_requirement='public_robots_required',updated_at=clock_timestamp()
            WHERE id=:id AND EXISTS (
                SELECT FROM attachment_parents p JOIN tender_documents d ON d.id=p.parent_document_id
                JOIN tenders t ON t.id=d.tender_id WHERE p.attachment_id=a.id
                  AND d.provenance='official_retrieval' AND t.review_state<>'excluded' AND {JAMMU_RECORD_ENABLED}
                  AND upper(coalesce(t.verified_reference,t.official_id))=:reference)
        """), {"id": row["id"], "method": ACCESS_RECOVERY_VERSION, "reference": matched[0], "kind": matched[1]}).rowcount
    return queued


def link_official_corrigendum_copies(conn):
    rows = conn.execute(text("""
        SELECT DISTINCT a.id, material.digest, material.source_url
        FROM attachment_inspections a JOIN attachment_parents p ON p.attachment_id=a.id
        JOIN tender_documents parent ON parent.id=p.parent_document_id
        JOIN tenders t ON t.id=parent.tender_id
        JOIN tender_documents snapshot ON snapshot.tender_id=t.id AND snapshot.provenance='official_retrieval'
        JOIN document_files print ON print.digest=snapshot.digest
        CROSS JOIN LATERAL jsonb_array_elements(print.findings #> '{buyer_finalization,history}') entry
        JOIN tender_documents material ON material.tender_id=t.id AND material.digest=entry->>'digest'
          AND material.provenance='official_retrieval'
        WHERE a.role='corrigendum' AND a.state='manual' AND a.digest IS NULL
          AND entry->>'kind'='material' AND entry->>'url'=a.url
          AND print.findings #>> '{buyer_finalization,reference}'=upper(coalesce(t.verified_reference,t.official_id))
          AND material.source_url LIKE 'https://aiimsrishikesh.edu.in/images/upload_documents/%'
    """)).mappings().all()
    for row in rows:
        if read_protected_original(row["digest"]) is None:
            continue
        conn.execute(text("""
            UPDATE attachment_inspections SET digest=:digest,retrieval_state='official_alternative',
                extraction_state='extracted',verification_state='unresolved',updated_at=clock_timestamp(),
                detail='An institutional copy matches the issuer’s published SHA-256. The material terms still need review.'
            WHERE id=:id AND state='manual' AND digest IS NULL
        """), dict(row))


def recover_interrupted(conn, *, local_ocr_only=False, local_manual_only=False):
    if local_manual_only:
        return conn.execute(text(f"""
            UPDATE attachment_inspections a SET state='queued',lease_token=NULL,lease_until=NULL,
                updated_at=clock_timestamp()
            WHERE a.state='running' AND a.lease_until<=clock_timestamp()
              AND a.recovery_method=:version AND {MANUAL_REPLAY_FILE}
        """), {"version": MANUAL_REPLAY_VERSION}).rowcount
    return conn.execute(text("""
        UPDATE attachment_inspections SET state='queued',lease_token=NULL,lease_until=NULL,
            updated_at=clock_timestamp()
        WHERE state='running' AND lease_until<=clock_timestamp()
          AND (NOT :ocr_only OR (digest IS NOT NULL AND recovery_method=:bilingual))
    """), {"ocr_only": local_ocr_only, "bilingual": BILINGUAL_OCR_RECOVERY_VERSION}).rowcount


def resolve_exact_attachment_duplicates(conn):
    """Retain every official link and one review for identical bytes in the same procurement scope."""
    conn.execute(text("SELECT pg_advisory_xact_lock(712054309)"))
    potential = conn.execute(text(f"""
        WITH parents AS (
            SELECT a.id, a.digest, a.role, a.kind, a.state, a.priority,
                array_agg(DISTINCT original.tender_id ORDER BY original.tender_id) AS scope
            FROM attachment_inspections a
            JOIN attachment_parents p ON p.attachment_id=a.id
            JOIN tender_documents original ON original.id=p.parent_document_id
            JOIN tenders t ON t.id=original.tender_id
            WHERE a.state IN ('manual','processed') AND a.extraction_state='extracted'
              AND a.duplicate_of IS NULL AND a.digest IS NOT NULL AND a.role='product_specification'
              AND (a.outcome IS NULL OR a.outcome NOT IN ('previously_processed_duplicate','confirmed_unrelated'))
            GROUP BY a.id
            HAVING bool_and(original.provenance='official_retrieval' AND {JAMMU_RECORD_ENABLED}
                AND t.review_state<>'excluded' AND EXISTS (
                    SELECT FROM tender_documents f WHERE f.tender_id=t.id AND f.digest=a.digest
                      AND f.source_url=a.url AND f.provenance='official_retrieval'))
        ), ranked AS (
            SELECT *,first_value(id) OVER group_order AS primary_id
            FROM parents WINDOW group_order AS (PARTITION BY digest,role,kind,scope
                ORDER BY (state='processed') DESC,priority DESC,id)
        )
        SELECT id,digest,primary_id FROM ranked WHERE state='manual' AND id<>primary_id ORDER BY digest,id
    """)).mappings()
    intact = {}
    resolved = 0
    for row in potential:
        digest = row["digest"]
        if digest not in intact:
            intact[digest] = read_protected_original(digest) is not None
        if not intact[digest]:
            continue
        resolved += conn.execute(text("""
            UPDATE attachment_inspections SET state='processed',duplicate=true,duplicate_of=:primary_id,
                outcome='previously_processed_duplicate',verification_state='shared_document_review',
                detail='Identical protected bytes and official parent tender scope. The linked primary holds the remaining review.',
                recovery_method='exact-duplicate-1',updated_at=clock_timestamp()
            WHERE id=:id AND state='manual' AND digest=:digest
        """), dict(row)).rowcount
    return resolved


def find_saved_copies(conn):
    # A saved original must be tied to the exact official URL.
    conn.execute(text("""
        WITH saved AS (
            SELECT DISTINCT ON (a.id) a.id,d.digest
            FROM attachment_inspections a JOIN tender_documents d ON d.source_url=a.url
            JOIN document_files f ON f.digest=d.digest AND f.kind=a.kind
            WHERE a.digest IS NULL AND a.state IN ('pending','queued','manual','blocked','failed')
              AND (a.access_requirement<>'public_robots_required' OR d.provenance='official_retrieval')
            ORDER BY a.id,(d.provenance='official_retrieval') DESC,d.imported_at DESC,d.id
        )
        UPDATE attachment_inspections a SET digest=s.digest,retrieval_state='local',duplicate=true,
            state=CASE WHEN a.state='queued' THEN 'queued' ELSE 'pending' END,
            outcome=NULL,last_error=NULL,retry_at=NULL,updated_at=clock_timestamp()
        FROM saved s WHERE a.id=s.id AND a.digest IS NULL AND a.state IN ('pending','queued','manual','blocked','failed')
    """))
