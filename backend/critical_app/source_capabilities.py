"""Observed publisher capabilities, separate from source registration and scope labels."""

from collections import defaultdict
from datetime import timedelta

from sqlalchemy import text

from critical_app.adapters.gem import ADVANCED, REGIONAL_BY_KEY
from critical_app.adapters.nic_organisations import ORGANISATIONS
from critical_app.adapters.punjab_haryana_buyers import EXACT_BUYER_BRANCHES


DIRECT_OPT_IN_SOURCES = frozenset({
    "aiims-jammu", "aiims-bathinda", "pgimer-chandigarh", "esic", "gmch-sector32", "tmc",
    "haryana-medical-education", "haryana-health", "nhm-uttarakhand", "uttarakhand-health",
})

# Routes are explicit. Buyer-state searches and hospital consignees have different
# scopes. National ministry results still need line-level delivery evidence.
GEM_ALTERNATIVES = {
    "phsc": ("punjab-health-systems",),
    "aims-mohali": ("aims-mohali", "mohali", "sas-nagar"),
    "pilbs-mohali": ("mohali", "sas-nagar"),
    "punjab-health": ("punjab-health-systems",),
    "pgimer-chandigarh": ("pgimer-chandigarh",),
    "pgimer-satellites": ("pgimer-chandigarh", "sangrur"),
    "hbch-punjab": ("tata-memorial-centre", "mohali", "sas-nagar", "sangrur"),
    "tmc": ("tata-memorial-centre",),
    "aiims-bathinda": ("bathinda",),
    "aiims-nci-jhajjar": ("jhajjar",),
    "aiims-jammu": ("samba", "jammu"),
    "esic": ("esic", "esic-alternate"),
    "esic-punjab-chandigarh": ("esic", "esic-alternate", "ludhiana", "chandigarh"),
    "esic-haryana": ("esic", "esic-alternate", "faridabad"),
    "bbmb-nangal": ("bbmb", "rupnagar"),
    "northern-railway-firozpur": ("firozpur", "ferozepur"),
    "jalandhar-defence-health": ("jalandhar",),
    "gmch-sector32": ("gmch-chandigarh",),
    "gmsh-sector16": ("chandigarh-gmsh16", "chandigarh-rks-gmsh16", "chandigarh-pmjay-gmsh16"),
    "chandigarh-health": ("chandigarh-gmsh16", "chandigarh-rks-gmsh16", "chandigarh-pmjay-gmsh16"),
    "gmc-nahan": ("gmc-nahan", "sirmaur"),
    "gmc-hamirpur": ("hamirpur",),
    "slbsgmch-nerchowk": ("mandi",),
    "himachal-district-hospitals": ("chamba", "hamirpur", "mandi", "kullu", "sirmaur"),
    "haryana-medical-education": ("haryana-medical-education",),
    "nhm-uttarakhand": ("uttarakhand-health",),
    "uttarakhand-health": ("uttarakhand-health",),
    "gmc-doon": ("dehradun",),
    "gmc-haldwani": ("nainital",),
    "gmc-doda": ("jk-medical-supplies",),
    "jk-district-hospitals": ("jammu", "samba", "srinagar-jk"),
    "aiims-kichha": ("udham-singh-nagar", "udam-singh-nagar"),
    "hnb-base-hospital": ("pauri-garhwal",),
}

NIC_ALTERNATIVES = {
    "punjab-health": (("punjab-eproc", "health-and-family-welfare"),),
    "punjab-district-hospitals": (("punjab-eproc", "health-and-family-welfare"),),
    "hpmscl": (("hp-etenders", "medical-services"),),
    "gmc-nahan": (("hp-etenders", "medical-education"),),
    "gmc-hamirpur": (("hp-etenders", "medical-education"),),
    "slbsgmch-nerchowk": (("hp-etenders", "medical-education"),),
    "nhm-himachal": (("hp-etenders", "health-department"),),
    "himachal-district-hospitals": (("hp-etenders", "health-department"),),
    "nhm-uttarakhand": (("uttarakhand-etenders", "nhm"),),
    "uttarakhand-health": (("uttarakhand-etenders", "medical-health"),),
    "gmc-doon": (("uttarakhand-etenders", "gmc-doon"),),
    "gmc-haldwani": (("uttarakhand-etenders", "gmc-haldwani"),),
    "hnb-base-hospital": (("uttarakhand-etenders", "gmc-srinagar-garhwal"),),
    "gmc-doda": (("jk-etenders", "health-and-medical-education"),),
    "jk-district-hospitals": (("jk-etenders", "health-and-medical-education"),),
    "chandigarh-health": (("chandigarh-etenders", "administration-health"),),
    "gmsh-sector16": (("chandigarh-etenders", "administration-health"),),
    "hbch-punjab": (("cppp", "tata-memorial-centre"),),
    "tmc": (("cppp", "tata-memorial-centre"),),
}

GEM_RELATED_BUYERS = {
    "bbmb-nangal": frozenset({"bbmb"}),
    "gmc-doda": frozenset({"jk-medical-supplies"}),
    "hbch-punjab": frozenset({"tata-memorial-centre"}),
    "punjab-health": frozenset({"punjab-health-systems"}),
}


def tagged_buyer_rows(conn):
    return list(conn.execute(text("""
        SELECT scope.key,o.source_key,count(*) AS observations,
            max(coalesce(o.reappeared_at,o.observed_at)) AS last_seen,
            count(DISTINCT t.id) AS candidates,
            count(DISTINCT t.id) FILTER (WHERE EXISTS (
                SELECT FROM tender_items i WHERE i.tender_id=t.id AND i.classification='confirmed'
            )) AS confirmed_equipment,
            count(DISTINCT a.id) AS verified_active
        FROM source_observations o
        CROSS JOIN LATERAL jsonb_array_elements_text(
            CASE WHEN jsonb_typeof(o.payload->'listed_buyer_scopes')='array'
                 THEN o.payload->'listed_buyer_scopes' ELSE '[]'::jsonb END
        ) AS scope(key)
        LEFT JOIN tenders t ON t.id=o.tender_id AND t.review_state<>'excluded'
        LEFT JOIN active_tenders a ON a.id=t.id
        GROUP BY scope.key,o.source_key ORDER BY scope.key,observations DESC,o.source_key
    """)).mappings())


def evidence_stages(conn):
    return {r["key"]: {k: v for k, v in r.items() if k != "key"} for r in conn.execute(text("""
        WITH membership AS (
            SELECT source_key AS key,id AS tender_id FROM tenders WHERE review_state<>'excluded'
            UNION
            SELECT o.source_key,o.tender_id FROM source_observations o JOIN tenders t ON t.id=o.tender_id
            WHERE t.review_state<>'excluded'
            UNION
            SELECT scope.key,o.tender_id FROM source_observations o JOIN tenders t ON t.id=o.tender_id
            CROSS JOIN LATERAL jsonb_array_elements_text(
                CASE WHEN jsonb_typeof(o.payload->'listed_buyer_scopes')='array'
                     THEN o.payload->'listed_buyer_scopes' ELSE '[]'::jsonb END
            ) AS scope(key)
            WHERE t.review_state<>'excluded'
        ), fields AS (
            SELECT tender_id,
                bool_or(field='purchased_item') AS equipment,
                bool_or(field='delivery_address') AS consignee,
                bool_or(field IN ('original_deadline','amended_deadline','official_amendment_submission_deadline')) AS deadline,
                bool_or(field IN ('corrigenda_listing','gem_corrigendum_result','effective_amendment_date')) AS amendment_check,
                bool_or(field='effective_terminal_status' AND value IN ('cancelled','withdrawn')) AS cancellation,
                bool_or(field IN ('ongoing_listing','effective_terminal_status','gem_cancelled_status')) AS legal_status
            FROM verification_evidence GROUP BY tender_id
        ), originals AS (
            SELECT DISTINCT j.tender_id FROM verification_steps s JOIN verification_jobs j ON j.id=s.job_id
            JOIN tender_documents d ON d.tender_id=j.tender_id AND d.digest=s.digest AND d.source_url=s.url
            WHERE d.provenance='official_retrieval' AND s.kind='document' AND s.evidence_checked_at IS NOT NULL
        ), attachments AS (
            SELECT d.tender_id,
                bool_or(a.role IN ('boq_line_items','boq_document') AND a.retrieval_state='downloaded') AS boq,
                bool_or(a.extraction_state='extracted') AS extracted
            FROM attachment_parents p JOIN tender_documents d ON d.id=p.parent_document_id
            JOIN attachment_inspections a ON a.id=p.attachment_id
            WHERE d.provenance='official_retrieval' GROUP BY d.tender_id
        ), allocated AS (
            SELECT DISTINCT tender_id FROM verified_equipment_destinations
        )
        SELECT m.key,count(o.tender_id) AS originals,
            count(*) FILTER (WHERE a.boq) AS boq,
            count(*) FILTER (WHERE a.extracted) AS extracted_attachments,
            count(*) FILTER (WHERE f.equipment) AS equipment,
            count(*) FILTER (WHERE f.consignee) AS consignee,
            count(d.tender_id) AS equipment_delivery,
            count(*) FILTER (WHERE f.deadline) AS deadline,
            count(*) FILTER (WHERE f.amendment_check) AS amendment_checks,
            count(*) FILTER (WHERE f.cancellation) AS cancellations_withdrawals,
            count(*) FILTER (WHERE f.legal_status) AS legal_status,
            count(v.id) AS verified_active
        FROM membership m LEFT JOIN fields f USING(tender_id) LEFT JOIN originals o USING(tender_id)
        LEFT JOIN attachments a USING(tender_id) LEFT JOIN allocated d USING(tender_id)
        LEFT JOIN active_tenders v ON v.id=m.tender_id GROUP BY m.key
    """)).mappings()}


def read_route_checks(conn):
    # Imported here because scan planning also imports the source preferences.
    from critical_app.scans import legacy_hites_gate_sql, scan_block_code_sql, scan_request_host_sql

    result = defaultdict(list)
    for row in conn.execute(text(f"""
        SELECT DISTINCT ON (p.source_key,p.page_key) p.source_key,p.page_key,p.url,p.status,p.completed_at,
            p.observation_count,p.error_code,p.scope_limit,{scan_block_code_sql()} AS block_code,s.started_at
        FROM scan_pages p JOIN scans s ON s.id=p.scan_id
        LEFT JOIN scan_hosts h ON h.host={scan_request_host_sql()}
        {legacy_hites_gate_sql()}
        ORDER BY p.source_key,p.page_key,s.started_at DESC,s.id DESC
    """)).mappings():
        key = row["page_key"].split(":")[1] if row["page_key"].startswith("deep:regional-") else row["page_key"]
        result[(row["source_key"],key)].append(row)
    return result


def scope_status(pages, now):
    newest = max((p["started_at"] for p in pages), default=None)
    successes = [p for p in pages if p["status"] == "completed" and p["completed_at"]]
    most_recent_check = max((p["completed_at"] for p in successes), default=None)
    if any(p["block_code"] for p in pages):
        return "blocked", most_recent_check
    if any(p["started_at"] == newest and p["status"] != "completed" for p in pages):
        return "partial" if successes else "attempted_unverified", most_recent_check
    if most_recent_check and most_recent_check < now - timedelta(days=7):
        return "stale", most_recent_check
    if successes:
        return ("observed" if any(p["observation_count"] for p in successes) else "checked_empty"), most_recent_check
    return "configured_unvalidated", None


def alternative_routes(key, catalog, checks, tagged, now):
    routes = []
    for query_key in GEM_ALTERNATIVES.get(key, ()):
        if query_key not in REGIONAL_BY_KEY:
            continue
        _, query = REGIONAL_BY_KEY[query_key]
        pages = sorted(checks[("gem", f"regional-{query_key}")], key=lambda p: p["started_at"], reverse=True)
        newest = [p for p in pages if p["started_at"] == pages[0]["started_at"]] if pages else []
        status, checked = scope_status(newest, now)
        geographic = query.form == "consignee"
        related = query_key in GEM_RELATED_BUYERS.get(key, ())
        scope = "geographic_proxy" if geographic else "related_buyer" if related else "exact_buyer"
        limit = {
            "geographic_proxy": "State and city discovery. Verify the issuing institution and each equipment destination.",
            "related_buyer": "The buyer publishes for a wider authority. Verify the facility and each equipment destination.",
            "exact_buyer": "The publisher search names a buyer. Verify the equipment and its contractual consignee.",
        }[scope]
        routes.append({"publisher": "gem", "method": query.form, "query": query.value, "parent": query.parent,
                       "url": ADVANCED, "scope": scope,
                       "status": status, "last_successful_check": checked,
                       "matches": None, "listing_pages": len(newest), "limit": limit})
    nic = set(NIC_ALTERNATIVES.get(key, ()))
    for (source, parent), branches in EXACT_BUYER_BRANCHES.items():
        if key in branches.values():
            nic.update((source, route) for route, name in ORGANISATIONS[source] if name == parent)
    for source, route in sorted(nic):
        page = f"organisation:{route}"
        pages = checks[(source,page)]
        status, checked = scope_status(pages, now)
        seen = tagged.get((key, source))
        if status in {"observed", "checked_empty"} and not seen:
            status = "parent_checked"
        routes.append({"publisher": source, "method": "organisation", "query": dict(ORGANISATIONS[source])[route],
                       "parent": None, "url": pages[0]["url"] if pages else catalog.get(source, {}).get("url"),
                       "status": status, "last_successful_check": checked, "matches": seen["observations"] if seen else 0,
                       "listing_pages": len(pages), "limit": "The parent listing and saved exact buyer matches are separate."})
    return routes
