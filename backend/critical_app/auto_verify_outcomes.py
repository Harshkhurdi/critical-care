"""Finalize verification jobs against the saved legal and tender evidence."""

from datetime import datetime, timedelta, timezone

from sqlalchemy import text

from critical_app.adapters import gem
from critical_app.adapters.aiims_jammu import JAMMU_RECORD_ENABLED
from critical_app.auto_verify_evidence import mark_conflict
from critical_app.auto_verify_sources import INSTITUTION_LISTINGS, IST, REGIONAL_INSTITUTION_LISTINGS, indian_deadline


GEM_DEADLINE_CONFLICT = "GeM's current listing timestamp and official document deadline differ."
MIRROR_DEADLINE_CONFLICT = "An official listing date still disagrees after checking the linked amendments."


def listing_deadline_agrees(value, day, exact):
    """Compare a publisher date or clock only at its shared precision with the original."""
    listed_day, listed_exact = indian_deadline(value.removesuffix(" IST"))
    if not listed_day:
        try:
            stamp = datetime.fromisoformat(value)
        except (TypeError, ValueError):
            return False
        if stamp.tzinfo is None:
            return False
        listed_exact = stamp.astimezone(IST)
        listed_day = listed_exact.date()
    return listed_day == day and (not exact or not listed_exact or exact == listed_exact)


def lock_tender(conn, tender_id):
    return conn.execute(text(f"""SELECT t.*, {JAMMU_RECORD_ENABLED} AS automatic_record,
        v.checked_at IS NOT NULL AS manual_legal,v.checked_at AS manual_checked_at,
        v.status AS manual_status,v.source_url AS manual_source_url,
        EXISTS(SELECT FROM manual_review_decisions r WHERE r.tender_id=t.id) AS manual_review
        FROM tenders t LEFT JOIN LATERAL (SELECT checked_at,status,source_url FROM tender_verifications
            WHERE tender_id=t.id ORDER BY checked_at DESC,id DESC LIMIT 1) v ON true
        WHERE t.id=:id FOR NO KEY UPDATE OF t"""),{"id":tender_id}).mappings().one()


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
                  and not listing_deadline_agrees(value, tender["deadline_date"], tender["deadline"])
                  and not (original and value in original_dates)]
    if mismatches:
        mark_conflict(conn, job, MIRROR_DEADLINE_CONFLICT, sorted(mismatches)[0])
        problems.append("Official listing and document deadlines still disagree.")
    elif (listing_dates and tender["deadline_verified"] and tender["auto_verification_conflict"]
          and not tender["manual_legal"] and not tender["manual_review"] and not problems):
        # A later, successful check may settle an old disagreement for that exact
        # mirror. Keep unrelated conflicts, including those on untouched mirrors.
        conn.execute(text("""WITH conflicts AS (
            SELECT e.id,(e.value=:conflict AND EXISTS (
                SELECT FROM verification_evidence checked WHERE checked.job_id=:job
                    AND checked.field='listing_effective_date' AND checked.source_url=e.source_url
                    AND checked.observed_at>e.observed_at))
                OR (e.value=:gem_conflict AND e.source_url=:gem_listing AND EXISTS (
                    SELECT FROM verification_evidence checked WHERE checked.job_id=:job
                        AND checked.field='gem_corrigendum_result' AND checked.value='extension'
                        AND checked.observed_at>e.observed_at)) AS resolved
            FROM verification_evidence e WHERE e.tender_id=:id AND e.field='conflict'
        ) UPDATE tenders SET auto_verification_conflict=false WHERE id=:id
            AND EXISTS (SELECT FROM conflicts WHERE resolved)
            AND NOT EXISTS (SELECT FROM conflicts WHERE NOT resolved)"""),
            {"id":tender["id"],"conflict":MIRROR_DEADLINE_CONFLICT,
             "job":job["id"],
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
    amendment_listing_kinds = INSTITUTION_LISTINGS.keys() - REGIONAL_INSTITUTION_LISTINGS.keys()
    if (any(s["kind"] == "gem_status" for s in steps) and not checked_gem_amendments
            and not any(s["kind"] in amendment_listing_kinds for s in steps)):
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
