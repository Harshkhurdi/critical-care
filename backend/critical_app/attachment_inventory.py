"""Inventory official attachment links from retained procurement PDFs."""

from datetime import datetime, timedelta, timezone
from hashlib import sha256
from itertools import islice
from urllib.parse import urlsplit

import pymupdf
from sqlalchemy import text

from critical_app.adapters.aiims_jammu import JAMMU_RECORD_ENABLED
from critical_app.attachment_access import reviewed_buyer_file
from critical_app.attachment_routes import FULFILMENT, PROCUREMENT_TEXT, REGION_TEXT, attachment_route, audited_url
from critical_app.document_extract import MAX_PAGES, PDF_EXTRACTION_LOCK
from critical_app.documents import read_protected_original


INVENTORY_BATCH = 25


def phase5_inventory(manifest):
    """Recover exact URL and page evidence from the archived originals."""
    links = {}
    excluded = set(manifest["excluded_link_sha256"])
    for digest in manifest["parent_sha256"]:
        blob = read_protected_original(digest)
        if blob is None:
            raise ValueError("One or more original PDFs in the evidence audit failed their checksum or are unavailable.")
        with PDF_EXTRACTION_LOCK, pymupdf.open(stream=blob, filetype="pdf") as pdf:
            for page in pdf:
                for link in page.get_links():
                    url = audited_url(link.get("uri"))
                    if url and sha256(url.encode()).hexdigest() not in excluded:
                        links.setdefault(url, set()).add((digest, page.number + 1))
    fingerprint = sha256("\n".join(sorted(links)).encode()).hexdigest()
    if len(links) != manifest["expected"] or fingerprint != manifest["url_set_sha256"]:
        raise ValueError("The archived link set did not match the evidence audit checksum.")
    return links


def priority_for(parent, role, now):
    score = {"corrigendum": 60, "boq_line_items": 45, "boq_document": 38, "product_specification": 28}.get(role, 15)
    if parent["deadline"] and parent["deadline"] > now:
        score += 35
    if parent["published"] and parent["published"] > now - timedelta(days=30):
        score += 12
    context = " ".join(str(parent[key] or "") for key in ("title", "context", "source_key"))
    if REGION_TEXT.search(context):
        score += 25
    if PROCUREMENT_TEXT.search(context):
        score += 10
    if parent["needs_evidence"]:
        score += 15
    if parent["review_state"] == "excluded":
        score -= 35
    return score


INVENTORY_PARENTS = """
        SELECT d.id, d.digest, d.provenance, t.published, t.deadline, t.title, t.source_key, t.review_state,
            coalesce(t.verified_reference,t.official_id) AS reference,
            concat(t.title,' ', f.findings #>> '{fields,buyer,value}',' ',
                f.findings #>> '{fields,organisation,value}') AS context,
            NOT EXISTS (SELECT FROM active_tenders a WHERE a.id=t.id) AND
                (t.deadline>now() OR NOT t.deadline_verified) AS needs_evidence
        FROM tender_documents d JOIN tenders t ON t.id=d.tender_id JOIN document_files f USING(digest)
        WHERE f.kind='pdf'
"""


def scan_additional_inventory(conn):
    """Inspect one bounded batch of newly saved, attributable official originals."""
    conn.execute(text("SELECT pg_advisory_xact_lock(712054308)"))
    rows = conn.execute(text(INVENTORY_PARENTS + f"""
        AND d.provenance='official_retrieval' AND t.review_state<>'excluded'
        AND {JAMMU_RECORD_ENABLED} AND d.source_url IS NOT NULL
        AND NOT EXISTS (SELECT FROM attachment_inventory_checkpoints c WHERE c.parent_document_id=d.id)
        ORDER BY needs_evidence DESC, t.deadline NULLS LAST, d.id
        LIMIT :limit
    """), {"limit": INVENTORY_BATCH}).mappings().all()
    added = 0
    for parent in rows:
        digest = parent["digest"]
        body = read_protected_original(digest)
        status = "original_unavailable"
        if body is not None:
            try:
                inventory = {}
                with PDF_EXTRACTION_LOCK, pymupdf.open(stream=body, filetype="pdf") as pdf:
                    status = "page_limit" if len(pdf) > MAX_PAGES else "inspected"
                    for index, page in enumerate(islice(pdf, MAX_PAGES), 1):
                        for link in page.get_links():
                            url = audited_url(link.get("uri"))
                            if url:
                                inventory.setdefault(url, set()).add((digest, index))
            except (RuntimeError, ValueError):
                status = "unreadable_pdf"
            else:
                added += save_inventory(conn, inventory, {digest: [parent]}, legacy=False)
        conn.execute(text("""
            INSERT INTO attachment_inventory_checkpoints(parent_document_id,status)
            VALUES (:id,:status)
        """), {"id": parent["id"], "status": status})
    return added, len(rows)


def save_inventory(conn, inventory, parents, *, legacy):
    added = 0
    now = datetime.now(timezone.utc)
    for url, pages in sorted(inventory.items()):
        host = urlsplit(url).netloc
        route = attachment_route(url)
        eligible = route.access == "public_robots_required"
        weights = [(parent, page, priority_for(parent, route.role, now)) for digest, page in pages
                   for parent in parents[digest]]
        reviewed = reviewed_buyer_file(url) if host == FULFILMENT else None
        path_reference = reviewed[0] if reviewed else None
        eligible = eligible and any(
            parent["review_state"] != "excluded" and parent["provenance"] == "official_retrieval"
            and (path_reference is None or path_reference == parent["reference"].upper())
            for parent, _, _ in weights
        )
        access = route.access if eligible or route.access == "manual" else "parent_requires_review"
        conn.execute(text("INSERT INTO scan_hosts(host) VALUES(:host) ON CONFLICT DO NOTHING"), {"host": host})
        inspection = conn.scalar(text("""
            INSERT INTO attachment_inspections(url,host,kind,role,legacy,priority,state,outcome,access_requirement,detail)
            VALUES(:url,:host,:kind,:role,:legacy,:priority,:state,:outcome,:access,:detail)
            ON CONFLICT(url) DO NOTHING RETURNING id
        """), {"url": url, "host": host, "kind": route.kind, "role": route.role, "legacy": legacy,
               "priority": max(weight for _, _, weight in weights), "state": "pending" if eligible else "manual",
               "outcome": None if eligible else "requires_manual_review", "access": access,
               "detail": route.explanation if access != "parent_requires_review" else "The original needs a matching official, non-excluded parent tender."})
        if inspection is None:
            inspection = conn.scalar(text("SELECT id FROM attachment_inspections WHERE url=:url"), {"url": url})
            if legacy:
                conn.execute(text("UPDATE attachment_inspections SET legacy=true WHERE id=:id AND NOT legacy"),
                             {"id": inspection})
        else:
            added += 1
        for parent, page, weight in weights:
            conn.execute(text("""
                INSERT INTO attachment_parents(attachment_id,parent_document_id,published_at,page_number,priority)
                VALUES (:id,:parent,:published,:page,:priority) ON CONFLICT DO NOTHING
            """), {"id": inspection, "parent": parent["id"], "published": parent["published"], "page": page,
                   "priority": weight})
    return added
