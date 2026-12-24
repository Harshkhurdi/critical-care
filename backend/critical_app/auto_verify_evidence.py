"""Apply explicit procurement fields while retaining source chronology and operator decisions."""
from datetime import datetime
import json
import re
from pathlib import PurePosixPath
from urllib.parse import unquote, urlsplit

from sqlalchemy import text

from critical_app.auto_verify_sources import IST, indian_deadline
from critical_app.delivery_geography import DeliveryGeography, classify_delivery
from critical_app.document_extract import PARSER_VERSION, delivery_record
from critical_app.documents import document_path, keep_original, read_protected_original
from critical_app.jkmscl_covers import reviewed_machinery_extension
from critical_app.adapters.gem import BID_NUMBER
from critical_app.adapters.hites import document_route as hites_document_route
from critical_app.amendment_documents import upload_reference
from critical_app.amendment_scope import additional_terms
from critical_app.hll_bathinda_delivery import (
    ATC_DIGEST as BATHINDA_ATC, DELIVERY_DOCUMENTS as BATHINDA_DELIVERY,
    MONITORING_DOCUMENTS as BATHINDA_MONITORING, ORIGINAL_DIGEST as BATHINDA_ORIGINAL,
    ORIGINAL_URL as BATHINDA_ORIGINAL_URL, REFERENCE as BATHINDA_REFERENCE,
    hll_bathinda_delivery, hll_bathinda_monitoring_review,
)
from critical_app.hll_hp_delivery import (
    HLL_HP_ATC, HLL_HP_ATC_URL, HLL_HP_BOQ, HLL_HP_BOQ_URL, HLL_HP_DELIVERY_LOCATION,
    HLL_HP_ISSUER_MIRROR, HLL_HP_ORIGINAL, HLL_HP_ORIGINAL_URL, HLL_HP_REFERENCE, HLL_HP_SPECIFICATIONS, hll_hp_purchase,
)
from critical_app.processing_metrics import measure
from critical_app.reviewed_purchase_packages import (
    VIJAYPUR_ITEM, VIJAYPUR_ORIGINAL, VIJAYPUR_REFERENCE, VIJAYPUR_SPEC_EXCERPT, VIJAYPUR_SPEC_URLS, VIJAYPUR_SPECIFICATION,
    vijaypur_purchase, without_package_binding,
)
from critical_app.reviewed_originals import HITES_JHAJJAR_2026, matching_reviewed_original
from critical_app.reviewed_gem_packages import (
    OBRA_ITEM, OBRA_LINKS, OBRA_ORIGINAL, OBRA_REFERENCE, OBRA_TERMS,
    PUDUCHERRY_ORIGINAL, PUDUCHERRY_REFERENCE, RAIPUR_ITEM, RAIPUR_LINKS, RAIPUR_ORIGINAL, RAIPUR_REFERENCE,
    RAIPUR_TERMS, SMGS_CONSUMABLES_ORIGINAL, SMGS_CONSUMABLES_REFERENCE, puducherry_delivery,
)
from critical_app.submission_windows import record_submission_window


def evidence(conn, job, field, value, location, excerpt, url, digest=None, observed_at=None):
    # A parser rerun is not a new publisher observation.
    observed_at = job.get("original_observed_at", observed_at)
    conn.execute(text("""
        INSERT INTO verification_evidence(job_id,tender_id,field,value,location,excerpt,source_url,
            document_hash,parser_version,observed_at)
        VALUES (:job,:tender,:field,:value,:location,:excerpt,:url,:digest,:version,coalesce(:at,clock_timestamp()))
    """), {"job": job["id"], "tender": job["tender_id"], "field": field, "value": str(value)[:600],
           "location": location[:180], "excerpt": excerpt[:750], "url": url, "digest": digest,
           "version": PARSER_VERSION, "at": observed_at})


def mark_conflict(conn, job, message, url, digest=None):
    evidence(conn, job, "conflict", message, "Official evidence comparison", message, url, digest)
    conn.execute(text("UPDATE tenders SET auto_verification_conflict=true WHERE id=:id"), {"id": job["tender_id"]})


def publication_stamp(date_field):
    if not date_field:
        return None
    day, exact = indian_deadline(date_field["value"])
    checked = datetime.now(IST)
    if not day or day > checked.date() or (exact and exact > checked):
        return None
    return exact or day


def publication_order(published, checked_at):
    """A date-only notice on the day of a check has no provable order."""
    observed = checked_at.astimezone(IST)
    if not isinstance(published, datetime):
        observed = observed.date()
    return (published > observed) - (published < observed)


def legal_attachment_reference(conn, findings):
    reference = conn.scalar(text("SELECT recognized_tender_amendment_reference(CAST(:findings AS jsonb))"),
                            {"findings": json.dumps(findings)})
    if reference:
        return reference
    fields = findings.get("fields", {})
    status = fields.get("declared_status", {}).get("value", "").casefold()
    if (status not in {"closed", "cancelled", "canceled", "withdrawn"}
            or not publication_stamp(fields.get("publication_date"))
            or any(note.startswith("Conflicting values") for note in findings.get("notes", []))):
        return None
    reference = fields.get("bid_reference", {}).get("value", "").upper()
    return reference if BID_NUMBER.fullmatch(reference) else None


def persist_buyer_snapshot(conn, job, tender, snapshot, url, digest, at):
    canonical = conn.scalar(text("""
        SELECT t.id FROM tenders t JOIN tender_documents d ON d.tender_id=t.id
        WHERE t.verified_reference=:reference AND t.source_key='gem'
          AND d.source_url=:original AND d.provenance='official_retrieval'
        LIMIT 1
    """), {"reference": snapshot["reference"], "original": snapshot["original_url"]})
    if not canonical or urlsplit(url).netloc != "aiimsrishikesh.edu.in":
        return "partial", "IDENTITY_UNCONFIRMED", "The buyer snapshot needs its matching protected official GeM original."
    provenance = snapshot["location"]
    evidence(conn, job, "buyer_snapshot_canonical_tender", canonical, provenance,
             "The buyer print names the same issuer reference and links the canonical GeM original.", url, digest, at)
    for key in ("displayed_status", "quantity", "submission_start", "closing", "opening"):
        if snapshot.get(key) is not None:
            evidence(conn, job, f"buyer_snapshot_{key}", snapshot[key], provenance,
                     "Corroborative institution-published buyer print. The date reflects the displayed snapshot.", url, digest, at)
    for row in snapshot["history"]:
        if row["kind"] == "material":
            retained = conn.scalar(text("""SELECT EXISTS(SELECT FROM tender_documents
                WHERE tender_id=:id AND digest=:digest AND provenance='official_retrieval')"""),
                                   {"id": tender["id"], "digest": row["digest"]})
            evidence(conn, job, "buyer_snapshot_amendment_hash", row["digest"], row["location"],
                     f"Material corrigendum issued {row['issued']} IST. The recorded SHA-256 {'matches a retained official document' if retained else 'needs a retained original to compare'}.",
                     url, digest, at)
        else:
            evidence(conn, job, "buyer_snapshot_extension", row["closing"], row["location"],
                     f"Revision issued {row['issued']} IST with bid opening {row['opening']} IST.", url, digest, at)
    return "complete", None, "Buyer print provenance and amendment history saved. Material terms keep their separate review state."


@measure("deadline_verification")
def explicit_deadline(conn, job, tender, date_field, url, digest, amendment_date=None):
    day, exact = indian_deadline(date_field["value"])
    if not day:
        return False
    published = publication_stamp(amendment_date)
    if amendment_date and not published:
        return False
    evidence(conn, job, "amended_deadline" if amendment_date else "original_deadline", exact or day,
             date_field["location"], date_field["value"], url, digest)
    previous_day, previous_exact = tender["deadline_date"], tender["deadline"]
    compatible = (day == previous_day and (not exact or not previous_exact or exact == previous_exact))
    if tender["manual_legal"]:
        if (job.get("action") == "reprocess_saved" or not published or tender["manual_status"] != "open"
                or tender["procurement_status"] in {"closed","cancelled","withdrawn"}):
            return True
        order = publication_order(published, tender["manual_checked_at"])
        if order < 0:
            return True
        if order == 0:
            if not compatible:
                mark_conflict(conn, job, "The revised deadline and operator check cannot be ordered.", url, digest)
                return False
            return True
    if published:
        prior = conn.scalar(text("""
            SELECT max(value) FROM verification_evidence WHERE tender_id=:id AND field='effective_amendment_date'
        """), {"id": tender["id"]})
        if prior:
            current_stamp = published.isoformat()
            if prior[:10] > current_stamp[:10]:
                return True
            if prior[:10] == current_stamp[:10]:
                both_exact = len(prior) > 10 and len(current_stamp) > 10
                if both_exact and prior > current_stamp:
                    return True
                if not both_exact or prior == current_stamp:
                    if not compatible:
                        mark_conflict(conn, job, "The order of amendments with conflicting deadlines is unresolved.", url, digest)
                        return False
                    if previous_exact and not exact:
                        return True
        evidence(conn, job, "effective_amendment_date", published.isoformat(), amendment_date["location"],
                 amendment_date["value"], url, digest)
    elif conn.scalar(text("""
        SELECT EXISTS(SELECT FROM verification_evidence WHERE tender_id=:id AND field='effective_amendment_date')
    """), {"id": tender["id"]}):
        return True
    elif tender["deadline_date"] and (day != tender["deadline_date"] or
            (tender["deadline"] and exact and tender["deadline"] != exact)):
        mark_conflict(conn, job, "Official documents disagree on the submission deadline.", url, digest)
        return False
    elif tender["deadline_verified"] and exact is None:
        return True
    if published and previous_day and (day > previous_day or (
        day == previous_day and exact and previous_exact and exact > previous_exact
    )):
        evidence(conn, job, "deadline_extended", exact or day, date_field["location"],
                 f"Previous effective deadline: {previous_exact or previous_day}. Revised: {date_field['value']}.",
                 url, digest)
    conn.execute(text("""UPDATE tenders SET deadline_date=:day,deadline=:exact,deadline_verified=:verified,
        procurement_status=CASE WHEN procurement_status='open' AND deadline IS DISTINCT FROM :exact
            THEN 'unknown' ELSE procurement_status END,
        verification_at=CASE WHEN procurement_status='open' AND deadline IS DISTINCT FROM :exact
            THEN NULL ELSE verification_at END WHERE id=:id"""),
                 {"day": day, "exact": exact, "verified": exact is not None, "id": tender["id"]})
    return True


def explicit_terminal(conn, job, tender, status, dated, identity_matches, url, digest):
    published = publication_stamp(dated)
    if not published or not identity_matches:
        return False
    current = tender["procurement_status"]
    if job.get("action") == "reprocess_saved":
        # Never refresh a status check from a local copy. A newly detected terminal
        # notice needs an independent legal check before changing an earlier decision.
        return current == status and bool(tender["verification_at"])
    if tender["manual_legal"]:
        if current == status:
            return True
        if tender["manual_status"] != "open":
            return False
        order = publication_order(published, tender["manual_checked_at"])
        if order < 0 and tender["manual_source_url"] == url:
            # The operator already checked this notice after publication.
            return True
        if order <= 0:
            return False
    if current in {"closed", "cancelled", "withdrawn"} and current != status:
        mark_conflict(conn, job, "Official terminal statuses disagree. Check the notice chronology.", url, digest)
        return False
    if current == "open" and tender["verification_at"]:
        if publication_order(published, tender["verification_at"]) <= 0:
            mark_conflict(conn, job, "The terminal notice is not demonstrably later than the official ongoing-status check.", url, digest)
            return False
    evidence(conn, job, "effective_terminal_status", status, dated["location"],
             f"{status} · notice dated {dated['value']}", url, digest)
    conn.execute(text("""UPDATE tenders SET procurement_status=:status,verification_at=clock_timestamp()
        WHERE id=:id"""), {"id": tender["id"], "status": status})
    return True


def record_amendment(conn, job, step, digest, notice, dated, schedule_related):
    url = step["url"]
    location = notice.get("location") or (dated.get("location") if isinstance(dated, dict) else None) or "Amendment document"

    def record(field, value, where, excerpt):
        evidence(conn, job, field, value, where, excerpt, url, digest)

    identifier = notice.get("identifier")
    if identifier:
        record("amendment_identifier", identifier, location,
               "Corrigendum identifier printed on the cover of the tender-specific notice.")
    if not publication_stamp(dated):
        record("unverified_amendment_date", "Review required", location,
               "The notice has no verified publication date in effect.")
        return "partial", "MATERIAL_AMENDMENT_REVIEW", "The material notice has no verified publication date in effect."
    if notice.get("superseding_terms"):
        record("superseding_buyer_terms", identifier or notice.get("reference") or "Review required",
               location, notice["superseding_terms"])
    for change in notice.get("technical_revisions") or ():
        date_field = {"value": change["issue_date"]}
        if not publication_stamp(date_field):
            continue
        change_location = change.get("location") or location
        where = f"{change_location} · specification row {change['row']} · {change['issue_date']}"
        record("technical_specification_previous", change["previous"], where,
               f"Tender Technical Specification: {change['previous']}")
        record("technical_specification_revised", change["revised"], where,
               f"Reply: Accepted. Amendments: {change['revised']}")
    attachments = notice.get("attachments") or ()
    for index, link in enumerate(attachments[:20]):
        prefix = f"{identifier}: " if identifier else ""
        record("amendment_attachment", link["url"], link.get("location") or location,
               f"{prefix}buyer-uploaded ATC document {index + 1}.")
        if schedule_related and job["action"] != "reprocess_saved":
            schedule_related(conn, job["id"], "related", link["url"])
    if len(attachments) > 20 or notice.get("unread_attachment"):
        record("unread_amendment_attachment", "Review required", location,
               "A buyer document link could not be associated, or the document link limit was reached.")
    # A technical reply reports what the issuer authorized. It does not establish eligibility,
    # the complete set of amended terms, or a replacement for the effective delivery/item lines.
    return "partial", "MATERIAL_AMENDMENT_REVIEW", "The dated notice and its supporting terms require legal or technical review."


def official_package_links(conn, tender_id, original_digest, expected_links):
    linked_pairs = set(conn.execute(text("""
        SELECT d.source_url,d.digest FROM tender_documents d
        JOIN attachment_inspections a ON a.url=d.source_url AND a.digest=d.digest
        JOIN attachment_parents p ON p.attachment_id=a.id
        JOIN tender_documents original ON original.id=p.parent_document_id AND original.tender_id=d.tender_id
        WHERE d.tender_id=:id AND d.provenance='official_retrieval' AND d.source_url=ANY(:urls)
          AND original.digest=:original AND original.provenance='official_retrieval'
    """), {"id": tender_id, "urls": list(expected_links), "original": original_digest}).all())
    if linked_pairs == set(expected_links.items()) and all(read_protected_original(digest) is not None for digest in set(expected_links.values())):
        return dict(linked_pairs)
    return {}


def reviewed_gem_package(conn, tender, findings, reference, digest):
    identity = reference, digest
    if identity == (PUDUCHERRY_REFERENCE, PUDUCHERRY_ORIGINAL):
        return puducherry_delivery(findings)
    if findings.get("items"):
        return findings
    if identity == (RAIPUR_REFERENCE, RAIPUR_ORIGINAL):
        if official_package_links(conn, tender["id"], digest, RAIPUR_LINKS):
            base = {"items": [], "destinations": findings.get("destinations", [])}
            matched = [row for row in base["destinations"] if row["location"] == "Page 2"
                       and row["address"] == "i.e. Trauma & Emergency" and row.get("delivery_days") == 120]
            if len(base["destinations"]) == len(matched) == 1:
                allocation = delivery_record(
                    "Department of Trauma & Emergency, AIIMS Raipur, Tatibandh, Chhattisgarh",
                    "Original page 2 · buyer terms · AIIMS Raipur Citizens' Charter page 4", 20,
                    delivery_days=120, excerpt=matched[0]["excerpt"],
                    item_description=RAIPUR_ITEM["description"], item_location=RAIPUR_ITEM["location"],
                    item_declared_quantity=20,
                )
                return {**findings, "items": [RAIPUR_ITEM], "destinations": [allocation],
                        "reviewed_delivery_geography": True, "reviewed_original_base": base}
            return {**findings, "items": [RAIPUR_ITEM], "reviewed_original_base": {"items": []}}
    if identity == (OBRA_REFERENCE, OBRA_ORIGINAL):
        if official_package_links(conn, tender["id"], digest, OBRA_LINKS):
            allocation = delivery_record(
                "Project Hospital, Obra Thermal Power Plant, 231219, Sonebhadra, Uttar Pradesh",
                "Original page 8 · buyer terms pages 1–3", 2, delivery_days=60,
                excerpt="Original pages 7–8, BOQ line 10 and buyer terms assign both pumps to Obra.",
                evidence_url=OBRA_TERMS, evidence_digest=OBRA_LINKS[OBRA_TERMS],
                item_description=OBRA_ITEM["description"], item_location=OBRA_ITEM["location"],
                item_declared_quantity=2,
            )
            base = {"items": [], "destinations": findings.get("destinations", [])}
            return {**findings, "items": [OBRA_ITEM], "destinations": [allocation], "reviewed_original_base": base}
    return findings


def persist_hites_lots(conn, job, tender, step, findings, digest, observed_at):
    """Retain explicit CPPP lot identities without displacing a reviewed chronology."""
    original = findings.get("reviewed_original_base") or findings
    printed = original.get("fields", {}).get("bid_reference", {}).get("value", "").upper()
    url = step["url"]
    if (step["kind"] != "document" or tender["source_key"] != "hites" or url != tender["url"]
            or not hites_document_route(url) or not printed.startswith("HITES/")
            or printed != tender["official_id"].upper() or findings.get("document_role") == "corrigendum"):
        return
    for lot in findings.get("lots", ()):
        key = lot["lot_key"]
        if not re.fullmatch(r"20\d{2}_(?:HITE|HITES|HLL)_\d{4,9}_\d{1,4}", key):
            continue
        day, exact = indian_deadline(lot.get("deadline"))
        conn.execute(text("""
            INSERT INTO tender_lots(tender_id,source_key,lot_key,lot_label,deadline_date,deadline_at,
                                    official_url,source_digest,observed_at,evidence)
            VALUES (:id,'hites',:key,:label,:day,:exact,:url,:digest,
                    coalesce(:at,clock_timestamp()),CAST(:evidence AS jsonb))
            ON CONFLICT (tender_id,source_key,lot_key) DO UPDATE SET
                deadline_date=excluded.deadline_date, deadline_at=excluded.deadline_at,
                official_url=excluded.official_url, source_digest=excluded.source_digest,
                observed_at=excluded.observed_at, evidence=excluded.evidence
            WHERE tender_lots.deadline_at IS NULL AND excluded.deadline_date IS NOT NULL
              AND (tender_lots.deadline_date IS NULL OR
                   (tender_lots.deadline_date=excluded.deadline_date AND excluded.deadline_at IS NOT NULL))
        """), {"id": tender["id"], "key": key, "label": lot["lot_label"], "day": day, "exact": exact,
               "url": url, "digest": digest, "at": observed_at,
               "evidence": json.dumps({**lot, "parent_reference": printed, "parser_version": PARSER_VERSION})})
        evidence(conn, job, "published_lot", key, lot["location"], lot["excerpt"], url, digest, observed_at)
        if day:
            evidence(conn, job, "published_lot_deadline", f"{key}: {lot['deadline']}", lot["location"],
                     lot["excerpt"], url, digest, observed_at)


def persist_document(conn, job, tender, step, blob, kind, digest, findings, *, schedule_related=None, observed_at=None):
    if job["action"] == "reprocess_saved":
        observed_at = conn.scalar(text("""
            SELECT imported_at FROM tender_documents WHERE tender_id=:id AND digest=:digest
                AND source_url=:url AND provenance='official_retrieval'
        """), {"id": tender["id"], "digest": digest, "url": step["url"]})
        if not observed_at or read_protected_original(digest) != blob:
            return "partial", "DOCUMENT_ERROR", "The saved official original could not be verified for this tender and URL."
        job = {**job, "original_observed_at": observed_at}
    findings = without_package_binding(findings)
    reviewed = matching_reviewed_original(tender, step, digest)
    if kind != "pdf":
        reviewed = None
    if reviewed:
        base = {key: findings.get(key, default) for key, default in
                (("fields", {}), ("field_excerpts", {}), ("items", []), ("destinations", []))}
        fields = {
            **findings.get("fields", {}),
            "bid_reference": {"value": reviewed.reference, "location": reviewed.first_page},
            "submission_deadline": {"value": reviewed.original_deadline, "location": reviewed.deadline_page or reviewed.first_page},
        }
        if reviewed.published:
            fields["publication_date"] = {"value": reviewed.published, "location": reviewed.first_page}
        else:
            fields.pop("publication_date", None)
        item_page = reviewed.item_page or reviewed.first_page
        items = [{"description": description, "category": category, "quantity": quantity, "unit": "units",
                  "location": item_page} for description, category, quantity in reviewed.lines]
        addresses = [
            delivery_record(
                reviewed.destination, reviewed.delivery_page, quantity, excerpt=reviewed.delivery_clause,
                delivery_days=reviewed.delivery_days,
                item_description=description, item_location=item_page, item_declared_quantity=quantity,
            )
            for description, _, quantity in reviewed.lines if reviewed.destination
        ]
        findings = {**findings, "fields": fields, "items": items, "destinations": addresses,
                    "reviewed_original_base": base,
                    "field_excerpts": {key: excerpt for key, excerpt in findings.get("field_excerpts", {}).items()
                                       if key not in {"bid_reference", "publication_date", "submission_deadline"}}}
    fields = findings.get("fields", {})
    value = lambda name: fields.get(name, {}).get("value", "")
    addresses = findings.get("destinations", [])
    notice = findings.get("amendment") or {}
    snapshot = findings.get("buyer_finalization")
    reference = (snapshot["reference"] if snapshot else value("bid_reference")).upper()
    if notice.get("appendix_date") and not reference and upload_reference(step["url"]) == notice.get("reference"):
        reference = notice["reference"]
    expected = (reviewed.reference if reviewed else
                tender["verified_reference"] or tender["official_id"]).upper()
    short_hll_reference = re.fullmatch(r"HLL/.+ & GEM/([0-9]{4})/([1-9][0-9]{3,17})", expected) if tender["source_key"] == "hll" else None
    if short_hll_reference and step["kind"] == "document" and step["url"] == tender["url"]:
        year, number = short_hll_reference.groups()
        if reference in {f"GEM/{year}/B/{number}", f"GEM/{year}/R/{number}"}:
            expected = reference
    attachment = conn.scalar(text("""
        SELECT EXISTS(SELECT FROM attachment_inspections WHERE url=:url AND digest=:digest)
    """), {"url": step["url"], "digest": digest})
    if step["kind"] != "related" and attachment:
        if legal_attachment_reference(conn, findings) != expected:
            return "partial", "SUPPORTING_EVIDENCE_ONLY", "The attachment is supporting evidence. The primary tender and delivery schedule need independent verification."
        step = {**step, "kind": "related"}
    if ((reference and reference != expected) or notice.get("conflicting_reference")
            or (notice.get("reference") and notice["reference"] != expected)):
        if notice:
            return "partial", "MATERIAL_AMENDMENT_REVIEW", "The material notice names a different or conflicting tender."
        return "partial","IDENTITY_MISMATCH","The document identifies a different tender. Its fields require review."
    url = step["url"]
    if reference == expected and kind == "pdf" and step["kind"] == "document" and url == tender["url"]:
        findings = reviewed_gem_package(conn, tender, findings, reference, digest)
        addresses = findings.get("destinations", [])
        if (reference, digest) == (SMGS_CONSUMABLES_REFERENCE, SMGS_CONSUMABLES_ORIGINAL):
            evidence(conn, job, "purchase_scope_non_qualifying", reference, "Pages 1 and 4–6",
                     "The complete five-line purchase lists circuits, tubing, interfaces and cannulas for SMGS Hospital.",
                     url, digest)
        if findings.get("reviewed_delivery_geography") and (reference, digest) == (RAIPUR_REFERENCE, RAIPUR_ORIGINAL):
            evidence(conn, job, "delivery_campus_review", "AIIMS Raipur",
                     "Buyer terms · purchaser contact",
                     "The exact buyer terms identify the Tatibandh campus. The original sends delivery to its Trauma and Emergency Department.",
                     RAIPUR_TERMS, RAIPUR_LINKS[RAIPUR_TERMS])
    if reference == expected == VIJAYPUR_REFERENCE and digest == VIJAYPUR_ORIGINAL and step["kind"] == "document":
        specifications = official_package_links(conn, tender["id"], digest, dict.fromkeys(VIJAYPUR_SPEC_URLS, VIJAYPUR_SPECIFICATION))
        resolved = vijaypur_purchase(findings, reference=reference, original_digest=digest, specifications=specifications)
        if resolved:
            findings, addresses = resolved, resolved["destinations"]
            for spec_url, spec_digest in specifications.items():
                evidence(conn, job, "purchase_specification", "PATIENT_MONITORS", "Specification page 1 · clause 1",
                         VIJAYPUR_SPEC_EXCERPT, spec_url, spec_digest)
        else:
            conn.execute(text("""
                UPDATE tender_items SET classification='review',quantity=NULL,quantity_unit=NULL
                WHERE tender_id=:id AND item_key=:key AND description=:description AND classification='confirmed'
            """), {"id": tender["id"], "key": f"doc:{digest}:0", "description": VIJAYPUR_ITEM})
            evidence(conn, job, "purchase_specification_unresolved", "Review required", "Purchase specification check",
                     "The monitor line requires both original links and their checksum-matched official specification.", url, digest)
    if (reference == expected == HLL_HP_REFERENCE and digest == HLL_HP_ORIGINAL
            and url in {HLL_HP_ORIGINAL_URL, HLL_HP_ISSUER_MIRROR} and step["kind"] == "document"):
        specifications = official_package_links(conn, tender["id"], digest, HLL_HP_SPECIFICATIONS)
        resolved = hll_hp_purchase(findings, reference=reference, original_digest=digest, specifications=specifications)
        if resolved:
            findings, addresses, fields = resolved, resolved["destinations"], resolved["fields"]
            evidence(conn, job, "purchase_specification", "Contractual installation schedule", HLL_HP_DELIVERY_LOCATION,
                     "The buyer-linked ATC requires installation at four named Himachal Pradesh facilities.", HLL_HP_ATC_URL, HLL_HP_ATC)
            evidence(conn, job, "purchase_specification", "Quantity cross-check", "BOQ CSV",
                     "The original's BOQ quantities agree with every reviewed installation schedule line.", HLL_HP_BOQ_URL, HLL_HP_BOQ)
        else:
            conn.execute(text("""
                UPDATE tender_items SET classification='review',quantity=NULL,quantity_unit=NULL
                WHERE tender_id=:id AND item_key LIKE :prefix AND evidence_url=:atc AND classification='confirmed'
            """), {"id": tender["id"], "prefix": f"doc:{digest}:%", "atc": HLL_HP_ATC_URL})
    if (reference == expected == BATHINDA_REFERENCE and digest == BATHINDA_ORIGINAL
            and url == BATHINDA_ORIGINAL_URL and step["kind"] == "document"):
        links = official_package_links(conn, tender["id"], digest, BATHINDA_DELIVERY)
        atc = read_protected_original(BATHINDA_ATC) if links == BATHINDA_DELIVERY else None
        resolved = hll_bathinda_delivery(
            findings, reference=reference, original_digest=digest, specifications=links, atc_blob=atc,
        )
        if resolved:
            findings, addresses, fields = resolved, resolved["destinations"], resolved["fields"]
        monitoring = official_package_links(conn, tender["id"], digest, BATHINDA_MONITORING)
        for location, excerpt, source_url, source_digest in hll_bathinda_monitoring_review(monitoring):
            evidence(conn, job, "monitoring_scope_review", "Review required", location, excerpt, source_url, source_digest)
    filename = unquote(PurePosixPath(urlsplit(url).path).name)[:160]
    if not filename.lower().endswith("."+kind):
        filename += "."+kind
    if job["action"] != "reprocess_saved":
        keep_original(document_path(digest), blob)
    extraction_failed = any("extraction failed" in note.casefold() or note.startswith(("OCR failed", "OCR was paused"))
                            for note in findings["notes"])
    conn.execute(text("""
        INSERT INTO document_files(digest,kind,bytes,findings) VALUES (:digest,:kind,:size,CAST(:findings AS jsonb))
        ON CONFLICT(digest) DO UPDATE SET findings=excluded.findings
        WHERE NOT :extraction_failed
          AND (NOT (document_files.findings ? 'matched_purchase_specifications')
               OR (excluded.findings ? 'matched_purchase_specifications'))
          AND (document_files.findings->>'parser_version' IS DISTINCT FROM excluded.findings->>'parser_version'
               OR ((excluded.findings ? 'reviewed_jkmscl_machinery') AND
                   NOT (document_files.findings ? 'reviewed_jkmscl_machinery'))
               OR ((excluded.findings ? 'reviewed_original_base') AND
                   NOT (document_files.findings ? 'reviewed_original_base'))
               OR ((excluded.findings ? 'reviewed_delivery_geography') AND
                   (document_files.findings->'destinations') IS DISTINCT FROM (excluded.findings->'destinations'))
               OR ((excluded.findings ? 'matched_purchase_specifications') AND
                   NOT (document_files.findings ? 'matched_purchase_specifications'))
               OR EXISTS (SELECT FROM jsonb_array_elements_text(document_files.findings->'notes') AS note(value)
                          WHERE note.value ILIKE '%failed%' OR note.value LIKE 'OCR was paused%'))
    """), {"digest":digest, "kind":kind, "size":len(blob), "findings":json.dumps(findings),
           "extraction_failed": extraction_failed})
    if job["action"] != "reprocess_saved":
        conn.execute(text("""
            INSERT INTO tender_documents(tender_id,digest,filename,source_url,provenance)
            VALUES (:id,:digest,:name,:url,'official_retrieval')
            ON CONFLICT(tender_id,digest,source_url) DO UPDATE SET provenance='official_retrieval'
        """), {"id":tender["id"], "digest":digest, "name":filename, "url":url})
    if reviewed_machinery_extension(tender, step, kind, digest) and conn.scalar(text("""
        SELECT EXISTS (
            SELECT FROM source_observations o
            CROSS JOIN LATERAL jsonb_array_elements(o.payload->'linked_notices') link
            WHERE o.source_key='jkmscl' AND o.tender_id=:id AND o.payload->>'url'=:original
              AND link->>'url'=:amendment
        )
    """), {"id": tender["id"], "original": tender["url"], "amendment": url}):
        evidence(conn, job, "official_amendment_submission_deadline", "2026-12-15T16:00:00+05:30",
                 "Page 1 · Corrigendum clause 1", "Revised submission deadline in the signed issuer notice.",
                 url, digest, observed_at)
        evidence(conn, job, "unreviewed_amendment_terms", "Review required", "Page 1 · Corrigendum and notes",
                 "The issuer describes the matter as sub judice and requires bids to be uploaded again. The notice cites 24 April and the cover dates the same reference 25 April.",
                 url, digest, observed_at)
        return "partial", "MATERIAL_AMENDMENT_REVIEW", "Published extension saved. Confirm the current legal position, amended BOQs and delivery schedule."
    if snapshot:
        return persist_buyer_snapshot(conn, job, tender, snapshot, url, digest, observed_at)
    if notice and (not reference or reference != notice.get("reference")):
        return "partial", "MATERIAL_AMENDMENT_REVIEW", "The material notice needs a matching original tender reference."
    if (BID_NUMBER.fullmatch(expected) or urlsplit(url).hostname in {"bidplus.gem.gov.in", "www.jkmsclbusiness.com"}) and reference != expected:
        return "partial","IDENTITY_UNCONFIRMED","The document did not confirm the listed issuer ID."
    if step["kind"] == "related" and reference != expected:
        return "partial","IDENTITY_UNCONFIRMED","The linked notice needs an explicit matching tender reference."
    # A programme with explicit lots does not establish a parent-level legal
    # outcome. Even a subsequent linked document may name just one of its lots.
    lot_scope = bool(findings.get("lots") or (reviewed and reviewed.per_lot_deadlines) or
                     (tender["source_key"] == HITES_JHAJJAR_2026.source
                      and tender["official_id"] == HITES_JHAJJAR_2026.listing_id
                      and tender["url"] == HITES_JHAJJAR_2026.url))
    if not lot_scope and tender["source_key"] == "hites":
        lot_scope = conn.scalar(text("SELECT EXISTS(SELECT FROM tender_lots WHERE tender_id=:id AND source_key='hites')"),
                                {"id": tender["id"]})
    lot_legal_fields = {"declared_status", "submission_deadline", "submission_start", "revised_deadline",
                        "revised_opening", "amendment_date"}
    for key, item in fields.items():
        evidence(conn, job, "lot_scope_" + key if lot_scope and key in lot_legal_fields else key,
                 item["value"], item["location"],
                 findings.get("field_excerpts", {}).get(key) or item["value"], url, digest)
    if reviewed and reviewed.scope_note:
        evidence(conn, job, "purchase_scope_review", reviewed.reference,
                 reviewed.item_page or reviewed.first_page, reviewed.scope_note, url, digest)
    if findings["notes"]:
        for note in findings["notes"]:
            evidence(conn,job,"extraction_note",note,"Document extraction",note,url,digest)
    if findings.get("review_required") or any(n.startswith("Conflicting values for") for n in findings["notes"]):
        mark_conflict(conn, job, "The document contains conflicting labeled fields.", url, digest)
        return "partial","FIELD_CONFLICT","Conflicting document fields require review."
    if extraction_failed:
        return "partial", "EXTRACTION_FAILED", "The official document was retained, but extraction failed."
    if attachment and job["action"] == "reprocess_saved":
        return "partial", "MATERIAL_AMENDMENT_REVIEW", "Matched attachment fields retained. Review the exact terms and dates before changing legal status."
    if findings.get("lots"):
        persist_hites_lots(conn, job, tender, step, findings, digest, observed_at)
    if lot_scope and (notice or step["kind"] == "related" or findings.get("document_role") == "corrigendum"
                      or fields.keys() & {"declared_status", "revised_deadline", "revised_opening"}):
        evidence(conn, job, "unreviewed_amendment_terms", "Review required", "Lot-specific legal scope",
                 "The programme has explicit lots. A separately attributable legal notice is required for each affected lot.",
                 url, digest, observed_at)
        return "partial", "MATERIAL_AMENDMENT_REVIEW", "Lot-specific legal fields retained; parent status and deadline unchanged."
    if findings.get("reverse_auction"):
        return "partial", "RA_STAGE_UNVERIFIED", "The official reverse-auction schedule and parent bid are recorded. The effective auction stage and supplier eligibility require separate evidence."
    if BID_NUMBER.fullmatch(expected) and "/R/" in expected:
        return "partial", "RA_STAGE_UNVERIFIED", "This reverse-auction document needs a separate stage and eligibility check."
    if (job["action"] == "reprocess_saved" and tender["auto_verification_conflict"]
            and reference == expected and not findings["notes"] and fields.get("submission_deadline")
            and not tender["manual_legal"] and not tender["manual_review"]):
        extraction_conflict = "The document contains conflicting labeled fields."
        if conn.scalar(text("""SELECT EXISTS(SELECT FROM verification_evidence WHERE tender_id=:id
            AND field='conflict' AND value=:conflict AND document_hash=:digest)
            AND EXISTS (SELECT FROM verification_evidence note WHERE note.tender_id=:id
                AND note.document_hash=:digest AND note.field='extraction_note'
                AND note.value='Conflicting values for submission_deadline in the same document.')
            AND NOT EXISTS (SELECT FROM verification_evidence note WHERE note.tender_id=:id
                AND note.document_hash=:digest AND note.field='extraction_note'
                AND note.value LIKE 'Conflicting values%'
                AND note.value<>'Conflicting values for submission_deadline in the same document.')"""),
            {"id":tender["id"],"conflict":extraction_conflict,"digest":digest}):
            evidence(conn,job,"resolved_extraction_conflict",digest,"Saved original review",
                     "The updated parser confirmed the same original without conflicting labels.",url,digest)
            conn.execute(text("""UPDATE tenders SET auto_verification_conflict=EXISTS (
                SELECT FROM verification_evidence f WHERE f.tender_id=:id AND f.field='conflict' AND NOT (
                    f.value=:conflict AND EXISTS(SELECT FROM verification_evidence r
                        WHERE r.tender_id=f.tender_id AND r.field='resolved_extraction_conflict'
                            AND r.document_hash=f.document_hash AND r.id>f.id))) WHERE id=:id"""),
                {"id":tender["id"],"conflict":extraction_conflict})
    dated = fields.get("amendment_date") or fields.get("publication_date")
    if not notice and (step["kind"] == "related" or fields.get("revised_deadline")) and any(
            "very little extractable text" in note or "was capped" in note or
            note.startswith(("OCR failed", "OCR was paused", "No readable notice", "Table geometry could not"))
            for note in findings["notes"]):
        return "partial", "MATERIAL_AMENDMENT_REVIEW", "Parts of the amendment remain unread. Check the complete notice."
    if notice:
        if notice.get("appendix_date"):
            dated = {"value": notice["appendix_date"], "location": notice.get("location") or "Amendment document"}
            evidence(conn, job, "amendment_date", dated["value"], dated["location"],
                     "Issue date on the buyer's technical reply sheet.", url, digest)
        return record_amendment(conn, job, step, digest, notice, dated, schedule_related)
    status = value("declared_status").casefold()
    if status == "canceled":
        status = "cancelled"
    terminal = status in {"closed", "cancelled", "withdrawn"}
    revised = fields.get("revised_deadline")
    if (revised or (terminal and step["kind"] == "related")) and publication_stamp(dated):
        extra = additional_terms(blob, kind, fields)
        if extra:
            location, excerpt = extra
            evidence(conn, job, "unreviewed_amendment_terms", "Review required", location, excerpt, url, digest)
            return "partial", "MATERIAL_AMENDMENT_REVIEW", "The notice contains additional terms requiring review."
    terminal_verified = terminal and explicit_terminal(
        conn, job, tender, status, dated, bool(reference and reference == expected), url, digest,
    )
    if step["kind"] == "related" or revised or findings.get("document_role") == "corrigendum":
        if reference != expected or not reference:
            return "partial", "IDENTITY_UNCONFIRMED", "The amendment needs a matching official tender reference."
        if not publication_stamp(dated):
            return "partial", "AMENDMENT_DATE_UNVERIFIED", "The amendment has no verified publication date in effect."
        if not revised and "The published revised submission deadline could not be read as a date." in findings["notes"]:
            return "partial", "AMENDMENT_DEADLINE_UNVERIFIED", "The published revised deadline is unresolved."
        if revised and not explicit_deadline(conn, job, tender, revised, url, digest, dated):
            return "partial", "AMENDMENT_DEADLINE_UNVERIFIED", "The revised deadline or amendment chronology is unresolved."
        if terminal and not terminal_verified:
            return "partial", "TERMINAL_STATUS_UNRESOLVED", "The dated terminal status conflicts with other evidence."
        if revised or terminal_verified:
            return "complete", None, "Dated, tender-specific amendment fields recorded."
        return "partial", "AMENDMENT_REVIEW", "Read the linked official notice for changes to legal or technical terms."
    if reference and BID_NUMBER.fullmatch(reference) and not tender["verified_reference"] and not tender["manual_legal"]:
        # A mirror with a shared issuer reference retains its own evidence when an older duplicate exists.
        conn.execute(text("SELECT pg_advisory_xact_lock(hashtextextended(:ref,101))"), {"ref":"gem:issuer-id:"+reference})
        overlap = conn.scalar(text("""SELECT EXISTS(SELECT FROM tenders WHERE id<>:id AND (verified_reference=:ref
            OR (:source IN ('aiims-rishikesh','hll','icmr') AND source_key IN ('gem','gem-global','aiims-bilaspur','hll','icmr')
                AND upper(official_id)=:ref)))"""),
            {"id":tender["id"],"ref":reference,"source":tender["source_key"]})
        if overlap:
            evidence(conn,job,"duplicate_reference",reference,"Issuer ID","This issuer ID belongs to another record.",url,digest)
            mark_conflict(conn,job,"Another tender already owns this exact issuer reference.",url,digest)
            return "partial", "DUPLICATE_REFERENCE", "The official document is saved. Review the matching canonical tender before counting its equipment."
        else:
            conn.execute(text("UPDATE tenders SET verified_reference=:ref WHERE id=:id"), {"id":tender["id"],"ref":reference})
    deadline_valid = not lot_scope
    if "submission_deadline" in fields:
        if lot_scope:
            evidence(conn, job, "original_deadline", value("submission_deadline"), fields["submission_deadline"]["location"],
                     "Original programme deadline. Current submission dates must be verified for each exact lot.", url, digest)
            deadline_valid = False
        else:
            deadline_valid = (not dated or bool(publication_stamp(dated))) and explicit_deadline(
                conn, job, tender, fields["submission_deadline"], url, digest,
            )
    if deadline_valid and observed_at and reference == expected and fields.get("submission_start") and fields.get("submission_deadline"):
        _, opens_at = indian_deadline(value("submission_start"))
        _, closes_at = indian_deadline(value("submission_deadline"))
        if opens_at and closes_at:
            record_submission_window(conn, tender, reference=reference, opens_at=opens_at, closes_at=closes_at,
                                     observed_at=observed_at, source_url=url, digest=digest,
                                     location=fields["submission_start"]["location"])
    if not tender["manual_legal"]:
        base = findings.get("reviewed_original_base", {}).get("destinations", [])
        original_consignee = " / ".join(dict.fromkeys(d["address"] for d in base))[:1200] or None
        replace_reviewed_consignee = (
            not tender["manual_review"] and bool(findings.get("reviewed_delivery_geography"))
            and original_consignee is not None and tender["consignee"] == original_consignee
        )
        conn.execute(text("""UPDATE tenders SET buyer=CASE WHEN lower(btrim(coalesce(buyer,''))) IN ('','n/a','na','not available')
            THEN coalesce(:buyer,buyer) ELSE buyer END,
            consignee=CASE WHEN :contractual THEN coalesce(:consignee,consignee) ELSE coalesce(consignee,:consignee) END
            WHERE id=:id"""), {"id":tender["id"], "buyer":value("buyer") or None,
            "contractual": bool(findings.get("matched_hll_delivery_schedule")) or replace_reviewed_consignee,
            "consignee":" / ".join(dict.fromkeys(d["address"] for d in addresses))[:1200] or None})
    matched_regions = set()
    evidence(conn, job, "delivery_document_reviewed", len(addresses), "Original document",
             "Number of delivery addresses the parser could identify.", url, digest)
    for note in findings["notes"]:
        if note.casefold().startswith(("delivery evidence review was capped", "review was capped", "text review was capped")):
            evidence(conn, job, "delivery_unresolved", "Unknown", "Original document", note, url, digest)
            break
    for destination in addresses:
        address, location = destination["address"], destination["location"]
        delivery_url, delivery_digest = destination.get("evidence_url", url), destination.get("evidence_digest", digest)
        excerpt = destination.get("excerpt") or address
        evidence(conn,job,"delivery_address",address,location,excerpt,delivery_url,delivery_digest)
        if destination.get("item_binding") == "single_purchase":
            evidence(conn, job, "delivery_item_binding", destination["item_description"], location,
                     f"Only purchase line ({destination['item_location']}) and only delivery destination: {excerpt}",
                     delivery_url, delivery_digest)
        geography = (DeliveryGeography(**destination["geography"]) if destination.get("geography")
                     else classify_delivery(address, value("office")))
        region = geography.region_key
        field = {"verified": "delivery_region", "outside": "delivery_outside", "unknown": "delivery_unresolved"}[geography.status]
        detail = f"{geography.reason} {address}"
        if geography.reference_url:
            detail += f" Geography reference {geography.reference_url}"
        evidence(conn,job,field,geography.state or "Unknown",location,detail,delivery_url,delivery_digest)
        for key in ("consignee_name", "institution", "city", "district", "pin_code", "quantity"):
            item = destination.get(key)
            if item not in (None, ""):
                evidence(conn,job,f"delivery_{key}",item,location,excerpt,delivery_url,delivery_digest)
        if region and not tender["manual_legal"]:
            matched_regions.add(region)
            conn.execute(text("""INSERT INTO tender_regions(tender_id,region_key,evidence,evidence_url,automatically_verified)
                VALUES (:id,:region,:evidence,:url,true) ON CONFLICT (tender_id,region_key) DO UPDATE
                SET superseded_at=NULL,evidence=excluded.evidence,evidence_url=excluded.evidence_url
                WHERE tender_regions.automatically_verified AND tender_regions.superseded_at IS NOT NULL"""),
                {"id":tender["id"],"region":region,"evidence":f"{location}, delivery address: {detail}","url":url})
    if job["action"] == "reprocess_saved" and not tender["manual_legal"]:
        conn.execute(text("""UPDATE tender_regions SET superseded_at=clock_timestamp()
            WHERE tender_id=:id AND automatically_verified AND evidence_url=:url
                AND superseded_at IS NULL AND NOT (region_key=ANY(:regions))"""),
            {"id":tender["id"],"url":url,"regions":sorted(matched_regions)})
    # Only a single official original supplies counted quantities. Alternative versions remain inspectable.
    other = conn.scalar(text("""SELECT EXISTS(SELECT FROM tender_items WHERE tender_id=:id
        AND classification='confirmed' AND item_key LIKE 'doc:%' AND item_key NOT LIKE :prefix)"""),
        {"id":tender["id"],"prefix":"doc:"+digest+":%"})
    for index,item in enumerate(findings["items"]):
        excerpt = item["description"]
        if item.get("quantity") is not None:
            excerpt += f" · quantity {item['quantity']}"
        item_url, item_digest = item.get("evidence_url", url), item.get("evidence_digest", digest)
        evidence(conn,job,"purchased_item",item["category"],item["location"],excerpt,item_url,item_digest)
        if tender["manual_review"] or other:
            continue
        conn.execute(text("""
            INSERT INTO tender_items(tender_id,item_key,description,category_key,classification,evidence,evidence_url,quantity,quantity_unit)
            VALUES (:id,:key,:description,:category,'confirmed',:evidence,:url,:qty,:unit)
            ON CONFLICT(tender_id,item_key) DO UPDATE SET classification='confirmed',description=excluded.description,
                category_key=excluded.category_key,evidence=excluded.evidence,
                evidence_url=excluded.evidence_url,quantity=excluded.quantity,quantity_unit=excluded.quantity_unit
            WHERE tender_items.classification<>'excluded'
        """), {"id":tender["id"],"key":f"doc:{digest}:{index}","description":item["description"],
               "category":item["category"],"evidence":f"{item['location']} · {excerpt}","url":item_url,
               "qty":item.get("quantity"),"unit":item.get("unit")})
    if job["action"] == "reprocess_saved" and not tender["manual_review"] and not other:
        current_keys = [f"doc:{digest}:{index}" for index in range(len(findings["items"]))]
        conn.execute(text("""UPDATE tender_items SET classification='review',quantity=NULL,quantity_unit=NULL
            WHERE tender_id=:id AND item_key LIKE :prefix AND classification='confirmed' AND NOT (item_key=ANY(:keys))"""),
            {"id": tender["id"], "prefix": f"doc:{digest}:%", "keys": current_keys})
    if not tender["manual_review"] and not other and (findings["items"] or job["action"] == "reprocess_saved"):
        # An excluded line may reject the upsert above. Derive the review decision
        # from the actual retained lines, and retract obsolete automatic confirmations.
        conn.execute(text("""UPDATE tenders SET review_state=CASE
            WHEN EXISTS (SELECT FROM tender_items WHERE tender_id=:id AND classification='confirmed')
            THEN 'confirmed' ELSE 'review' END
            WHERE id=:id AND review_state<>'excluded'"""), {"id":tender["id"]})
    if other and findings["items"] and not tender["manual_review"]:
        mark_conflict(conn, job, "Multiple original versions contain purchased items. Check line and quantity changes.",url,digest)
    if terminal and not terminal_verified:
        return "partial", "TERMINAL_STATUS_UNRESOLVED", "Terminal status needs a matching, in-effect official notice."
    if not deadline_valid:
        return "partial", "DEADLINE_UNVERIFIED", "The source deadline or its publication date could not be verified."
    if not findings["items"]:
        return "partial","ITEM_UNCONFIRMED","No unambiguous qualifying purchase line was found in this document."
    return "complete",None,"Purchased-item and available tender fields recorded."
