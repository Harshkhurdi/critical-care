"""Required procurement authorities and independently measured connector coverage."""

from collections import defaultdict
from datetime import timedelta
import json
from pathlib import Path

from sqlalchemy import text

from critical_app.adapters import ADAPTERS
from critical_app.adapters.nic_organisations import ORGANISATIONS
from critical_app.adapters.aiims_jammu import IDENTITY_PREFIX as JAMMU_IDENTITY_PREFIX
from critical_app.adapters.nic_portal import PORTALS, WEEK_SOURCES
from critical_app.auto_verify_sources import AUTOMATIC_SOURCES, INSTITUTION_LISTINGS
from critical_app.scans import (
    legacy_hites_gate_sql, listing_position, retry_listing_sql, scan_block_code_sql, scan_request_host_sql,
)
from critical_app.source_capabilities import (
    DIRECT_OPT_IN_SOURCES, alternative_routes, evidence_stages, read_route_checks, tagged_buyer_rows,
)


REQUIRED = {
    "National and state portals": (
        ("gem", "GeM All Bids"), ("gem-global", "GeM Global Tender Enquiry"),
        ("cppp", "Central Public Procurement Portal"), ("cppp-epublish", "CPPP ePublishing"),
        ("punjab-eproc", "Punjab eProcurement"), ("chandigarh-etenders", "Chandigarh eTenders"),
        ("hp-etenders", "Himachal Pradesh eTenders"), ("jk-etenders", "Jammu and Kashmir eTenders"),
        ("haryana-etenders", "Haryana eTenders"), ("uttarakhand-etenders", "Uttarakhand eTenders"),
        ("esic", "Employees’ State Insurance Corporation"), ("defence-eproc", "Defence eProcurement"),
        ("ireps", "Indian Railways eProcurement"), ("hll", "HLL Lifecare"), ("hites", "HITES"),
        ("icmr", "Indian Council of Medical Research"), ("aiims-central", "Central AIIMS procurement"),
    ),
    "Punjab and Chandigarh": (
        ("pgimer-chandigarh", "PGIMER Chandigarh"), ("gmch-sector32", "GMCH Sector 32"),
        ("gmsh-sector16", "GMSH Sector 16"), ("bfuhs", "BFUHS Faridkot"), ("gmc-patiala", "GMC Patiala"),
        ("gmc-amritsar", "GMC Amritsar"), ("ggsmch", "Guru Gobind Singh Medical College and Hospital"),
        ("aims-mohali", "AIMS Mohali"), ("phsc", "Punjab Health Systems Corporation"),
        ("punjab-dmer", "Punjab Medical Education and Research"), ("punjab-health", "Punjab Health and Family Welfare"),
        ("nhm-punjab", "NHM Punjab"), ("pgimer-satellites", "PGIMER satellite centres"),
        ("esic-punjab-chandigarh", "ESIC in Punjab and Chandigarh"),
        ("pilbs-mohali", "Punjab Institute of Liver and Biliary Sciences, Mohali"),
        ("bbmb-nangal", "Bhakra Beas Management Board, Nangal"),
        ("northern-railway-firozpur", "Northern Railway Firozpur Division"),
        ("jalandhar-defence-health", "Jalandhar defence medical facilities"),
        ("punjab-district-hospitals", "Punjab government district hospitals"),
        ("chandigarh-health", "Chandigarh Administration Health Department"),
        ("hbch-punjab", "Homi Bhabha Cancer Hospital and Research Centre"), ("tmc", "Tata Memorial Centre"),
        ("aiims-bathinda", "AIIMS Bathinda"),
    ),
    "Himachal Pradesh": (
        ("hpmscl", "Himachal Pradesh Medical Services Corporation"), ("aiims-bilaspur", "AIIMS Bilaspur"),
        ("igmc-shimla", "IGMC Shimla"), ("rpgmc-tanda", "Dr. RPGMC Tanda"), ("slbsgmch-nerchowk", "SLBSGMCH Nerchowk"),
        ("gmc-nahan", "GMC Nahan"), ("gmc-chamba", "GMC Chamba"), ("gmc-hamirpur", "GMC Hamirpur"),
        ("aimss", "Atal Institute of Medical Super Specialities"), ("kamla-nehru", "Kamla Nehru State Hospital"),
        ("nhm-himachal", "NHM Himachal Pradesh"), ("himachal-health", "Himachal Pradesh Health Department"),
        ("himachal-medical-education", "Himachal Pradesh Medical Education"),
        ("himachal-district-hospitals", "Himachal Pradesh government district hospitals"),
    ),
    "Haryana": (
        ("hmscl", "Haryana Medical Services Corporation"), ("pgims-rohtak", "PGIMS Rohtak"),
        ("uhsr-rohtak", "University of Health Sciences Rohtak"), ("aiims-nci-jhajjar", "AIIMS NCI Jhajjar"),
        ("kcgmc-karnal", "KCGMC Karnal"), ("mamc-agroha", "MAMC Agroha"), ("bps-gmc", "BPS Government Medical College"),
        ("shkm-gmc", "SHKM Government Medical College"), ("gmc-narnaul", "Government Medical College Narnaul"),
        ("esic-haryana", "ESIC in Haryana"),
        ("haryana-medical-education", "Directorate of Medical Education and Research, Haryana"),
        ("haryana-health", "Haryana state health departments"), ("haryana-district-hospitals", "Haryana government district hospitals"),
    ),
    "Uttarakhand": (
        ("aiims-rishikesh", "AIIMS Rishikesh"), ("nhm-uttarakhand", "NHM Uttarakhand"),
        ("uttarakhand-medical-education", "Department of Medical Education"),
        ("uttarakhand-health", "Directorate of Medical Health and Family Welfare"),
        ("aiims-kichha", "AIIMS Kichha delivery site"), ("hnb-base-hospital", "HNB Base Hospital"),
        ("gmc-doon", "Government Doon Medical College"), ("gmc-haldwani", "GMC Haldwani"),
        ("gmc-srinagar-garhwal", "GMC Srinagar Garhwal"), ("gmc-almora", "Government Medical College Almora"),
        ("hnbumu", "HNB Uttarakhand Medical Education University"),
        ("uttarakhand-district-hospitals", "Uttarakhand government district hospitals"),
    ),
    "Jammu and Kashmir": (
        ("aiims-jammu", "AIIMS Jammu institutional connector"), ("jkmscl", "JKMSCL"), ("skims", "SKIMS Soura"),
        ("gmc-jammu", "GMC Jammu"), ("gmc-srinagar", "GMC Srinagar"), ("gmc-kathua", "GMC Kathua"),
        ("gmc-rajouri", "GMC Rajouri"), ("gmc-anantnag", "GMC Anantnag"), ("gmc-baramulla", "GMC Baramulla"),
        ("gmc-doda", "GMC Doda"), ("nhm-jk", "NHM Jammu and Kashmir"),
        ("jk-district-hospitals", "Jammu and Kashmir government district hospitals"),
    ),
}

NEW_OR_EXPANDED_INSTITUTIONAL_ROUTES = {
    "bps-gmc", "bfuhs", "rpgmc-tanda", "gmc-srinagar-garhwal", "hnbumu",
    "aiims-jammu", "gmc-amritsar", "gmc-kathua", "gmc-anantnag", "gmc-srinagar", "gmc-baramulla",
    "nhm-jk", "gmc-almora", "hites", "hmscl", "kcgmc-karnal", "uhsr-rohtak",
}

CLASSIFICATIONS = (
    "automated_validated", "automated_partial", "manual_only", "shared_publication",
    "permission_required", "temporarily_unavailable", "no_relevant_route", "not_implemented", "user_disabled",
)

SCOPED_DISCOVERY = {
    "pilbs-mohali": "Punjab eProcurement · exact PILBS buyer under Medical Education and Research",
    "bbmb-nangal": "GeM · BBMB buyer under the Ministry of Power and a separately checked Nangal hospital consignee",
    "northern-railway-firozpur": "GeM · Firozpur and Ferozepur consignee searches with exact Railway hospital review",
    "jalandhar-defence-health": "GeM · Jalandhar consignee search with exact Military Hospital review",
    "punjab-district-hospitals": "Punjab eProcurement · PHSC Medical Wing with exact hospital names where published",
    "chandigarh-health": "GeM · exact GMSH16 buyer in Chandigarh and Chandigarh eTenders · GMSH Sector 16 branch",
    "mamc-agroha": "Haryana eTenders · exact Maharaja Agrasen Medical College buyer branch",
    "aiims-kichha": "AIIMS Rishikesh · exact campus listing and independent contractual consignee evidence",
    "hnb-base-hospital": "Uttarakhand eTenders · Garhwal medical college buyer with separate HNB delivery review",
}

SHARED_LISTINGS = {
    "gmc-narnaul": ("shkm-gmc", "listing_institution", "Narnaul notices published by SHKM"),
    "ggsmch": ("bfuhs", "listing_institution", "GGSMCH notices in the BFUHS register"),
    "hnb-base-hospital": ("gmc-srinagar-garhwal", "listing_institution", "Explicit HNB Base Hospital notices"),
    "aiims-kichha": ("aiims-rishikesh", "listed_delivery_scope", "Explicit Kichha listings at AIIMS Rishikesh"),
}


def read_shared_listings(conn):
    return {row["key"]: row for row in conn.execute(text("""
        WITH scopes AS (
            SELECT key,parent,field FROM unnest(CAST(:keys AS text[]),CAST(:parents AS text[]),CAST(:fields AS text[]))
                AS scope(key,parent,field)
        )
        SELECT s.key,count(*) AS observations,max(coalesce(o.reappeared_at,o.observed_at)) AS last_seen,
            count(DISTINCT t.id) AS candidates,
            count(DISTINCT t.id) FILTER (WHERE EXISTS (
                SELECT FROM tender_items i WHERE i.tender_id=t.id AND i.classification='confirmed'
            )) AS confirmed_equipment,
            count(DISTINCT a.id) FILTER (WHERE s.key NOT IN ('aiims-kichha','hnb-base-hospital')) AS verified_active
        FROM scopes s JOIN source_observations o ON o.source_key=s.parent AND (o.payload ->> s.field)=s.key
        LEFT JOIN tenders t ON t.id=o.tender_id AND t.review_state<>'excluded'
        LEFT JOIN active_tenders a ON a.id=t.id
        GROUP BY s.key
    """), {"keys": list(SHARED_LISTINGS), "parents": [v[0] for v in SHARED_LISTINGS.values()],
            "fields": [v[1] for v in SHARED_LISTINGS.values()]}).mappings()}


def source_audits():
    audited = {}
    for file_name in ("phase6_national_source_audit.json", "phase6_priority_source_audit.json", "phase7_source_audit.json"):
        path = Path(__file__).with_name(file_name)
        if path.is_file():
            audited.update(json.loads(path.read_text(encoding="utf-8")))
    return audited


def read_source_activity(conn):
    return {row["source_key"]: row for row in conn.execute(text(f"""
        WITH latest AS (
            SELECT DISTINCT ON (p.source_key) p.source_key,p.scan_id,s.status AS scan_status,s.mode,s.started_at
            FROM scan_pages p JOIN scans s ON s.id=p.scan_id
            ORDER BY p.source_key,s.started_at DESC,s.id DESC
        ), scoped AS (
            SELECT l.source_key,l.mode,l.started_at,l.scan_status,count(*) AS expected_pages,
                count(*) FILTER (WHERE p.status='completed') AS completed_pages,
                count(*) FILTER (WHERE p.status<>'completed') AS remaining_pages,
                bool_or(p.status='failed' AND p.error_code='CAPTCHA_REQUIRED') AS has_captcha,
                bool_or(p.status IN ('pending','running')) AS in_progress,
                bool_or(l.scan_status<>'cancelled' AND {scan_block_code_sql()} IS NULL
                    AND c.status NOT IN ('user_disabled','permission_required','manual_only')
                    AND (c.key<>ALL(:opt_in) OR c.direct_opt_in) AND (
                    {retry_listing_sql()} OR
                    (p.status IN ('paused','deferred') AND NOT EXISTS (
                        SELECT FROM scan_pages held WHERE {scan_request_host_sql('held')}={scan_request_host_sql()}
                            AND held.status='failed' AND held.retry_at>now()
                    )))) AS can_resume
            FROM latest l JOIN scan_pages p USING(source_key,scan_id) JOIN sources c ON c.key=p.source_key
            LEFT JOIN scan_hosts h ON h.host={scan_request_host_sql()}
            {legacy_hites_gate_sql()}
            GROUP BY l.source_key,l.mode,l.started_at,l.scan_status
        ), errors AS (
            SELECT DISTINCT ON (p.source_key) p.source_key,p.error_code,p.detail AS last_error
            FROM latest l JOIN scan_pages p USING(source_key,scan_id)
            WHERE p.status='failed' AND p.error_code IS NOT NULL
            ORDER BY p.source_key,p.last_attempt DESC NULLS LAST,p.page_number
        )
        SELECT scoped.*,errors.error_code,errors.last_error FROM scoped LEFT JOIN errors USING(source_key)
    """), {"opt_in": sorted(DIRECT_OPT_IN_SOURCES)}).mappings()}


def read_source_tenders(conn):
    return {row["source_key"]: row for row in conn.execute(text("""
        WITH seen AS (
            SELECT source_key,tender_id FROM source_observations WHERE tender_id IS NOT NULL
            UNION SELECT source_key,id FROM tenders
        )
        SELECT s.source_key,count(*) AS candidates,
            count(*) FILTER (WHERE EXISTS (SELECT FROM tender_items i WHERE i.tender_id=t.id AND i.classification='confirmed')) AS confirmed_equipment,
            count(*) FILTER (WHERE a.id IS NOT NULL) AS verified_active
        FROM seen s JOIN tenders t ON t.id=s.tender_id LEFT JOIN active_tenders a ON a.id=t.id
        WHERE t.review_state<>'excluded' GROUP BY s.source_key
    """)).mappings()}


def recovery_action(automation, activity):
    if automation == "user_disabled":
        return None
    if activity.get("has_captcha"):
        return "Check the official portal manually and import the evidence."
    if activity.get("can_resume"):
        return "Resume remaining pages in Scan Monitor."
    if activity.get("in_progress"):
        return "Check the running scan in Scan Monitor."
    if activity.get("last_error"):
        return "Review the latest portal error in Scan Monitor."
    return {
        "manual_only": "Open the official portal and import the evidence.",
        "shared_publication": "Use the monitored shared portal for current listings.",
        "permission_required": "Manual official lookup or written portal permission is needed.",
        "temporarily_unavailable": "Recheck official access before enabling collection.",
        "automated_partial": "Validate the remaining listing scope.",
    }.get(automation)


def discovery_methods(key):
    institutional = {
        "bfuhs": "BFUHS dated tender and quotation register with official View links",
        "bps-gmc": "BPS procurement notices and quotations in the paginated news register",
        "rpgmc-tanda": "Tanda tender and quotation register",
        "gmc-srinagar-garhwal": "Garhwal medical college notices including explicitly named HNB quotations",
        "hnbumu": "HNB Medical University visible tender register",
    }
    if key in institutional:
        return [institutional[key]]
    if key in SCOPED_DISCOVERY:
        return [SCOPED_DISCOVERY[key]]
    if key in PORTALS:
        return (["Rolling tenders and corrigenda", "Closing Today"]
                + (["Closing within seven days"] if key in WEEK_SOURCES else [])
                + (["Public organisation listings"] if key in ORGANISATIONS else []))
    if key == "gem":
        return ["Public keyword search", "Advanced category, BOQ, buyer and consignee searches"]
    if key == "gem-global":
        return ["Public Global Tender Enquiry ongoing list"]
    if key == "aiims-jammu":
        return ["Historical institutional tenders", "Historical institutional quotations", "Historical tender archive",
                "Historical quotation archive", "Historical issuer-reference retrieval"]
    if key == "aiims-bilaspur":
        return ["Institutional GeM, CPPP and notice-inviting-quotation sections"]
    if key == "hites":
        return ["Current HITES tender register", "Regional archive title and reference searches",
                "Official HITES document lists"]
    if key == "hll":
        return ["Current HLL tender register and regional equipment package details", "Official HLL tender archive"]
    if key == "hmscl":
        return ["Official approved equipment rate contracts"]
    if key == "icmr":
        return ["Current ICMR tenders", "Target equipment and medical package title searches"]
    return ["Reviewed institutional listing"] if key in ADAPTERS else []


def checked_method(key, page):
    if key in PORTALS:
        if page.startswith("organisation:"):
            return "Public organisation listings"
        if page.startswith("closing-week:"):
            return "Closing within seven days"
        if page.startswith("closing-today:"):
            return "Closing Today"
        return "Rolling tenders and corrigenda"
    if key == "hites":
        index = 2 if page.startswith("documents:") else int(page.startswith("archive:"))
        return discovery_methods(key)[index]
    if key == "hll":
        return discovery_methods(key)[int(page.startswith("archive"))]
    if key == "icmr":
        return discovery_methods(key)[int(page.startswith("title:"))]
    if key == "aiims-jammu":
        if page.startswith(JAMMU_IDENTITY_PREFIX):
            return discovery_methods(key)[4]
        return dict(zip(("tenders", "quotations", "tender-archive", "quotation-archive"),
                        discovery_methods(key))).get(page, "Other saved listing")
    if key == "gem":
        return discovery_methods(key)[1 if page.startswith("deep:regional-") else 0]
    return next(iter(discovery_methods(key)), "Other saved listing")


def read_source_requirements(conn):
    sources = {row["key"]: row for row in conn.execute(text(
        "SELECT key,name,url,status,detail,direct_opt_in FROM sources"
    )).mappings()}
    validations = conn.execute(text("""
        SELECT source_key,scan_id,page_key,url,completed_at,scope_limit,error_code,status,observation_count FROM scan_pages
        WHERE completed_at IS NOT NULL OR error_code='CAPTCHA_REQUIRED' ORDER BY completed_at DESC NULLS LAST
    """)).mappings()
    by_source = defaultdict(list)
    for page in validations:
        by_source[page["source_key"]].append(page)
    document_checks = set(conn.execute(text("""
        SELECT t.source_key FROM tender_documents d JOIN tenders t ON t.id=d.tender_id
        WHERE d.provenance='official_retrieval'
        UNION
        SELECT o.source_key FROM tender_documents d
        JOIN source_observations o ON o.tender_id=d.tender_id AND o.payload->>'url'=d.source_url
        WHERE d.provenance='official_retrieval'
    """)).scalars())
    verified_original_sources = set(conn.execute(text("""
        SELECT DISTINCT o.source_key
        FROM source_observations o JOIN verification_jobs j ON j.tender_id=o.tender_id
        JOIN verification_steps v ON v.job_id=j.id AND v.url=o.payload->>'url'
        JOIN tender_documents d ON d.tender_id=o.tender_id AND d.source_url=v.url AND d.digest=v.digest
        WHERE o.source_key=ANY(:scoped) AND d.provenance='official_retrieval' AND v.kind='document'
          AND v.state IN ('complete','partial') AND v.evidence_checked_at IS NOT NULL
          AND o.payload->>'kind' IN ('tender','quotation')
    """), {"scoped": sorted(NEW_OR_EXPANDED_INSTITUTIONAL_ROUTES)}).scalars())
    activity = read_source_activity(conn)
    counts = read_source_tenders(conn)
    audits = source_audits()
    assistance = dict(conn.execute(text("""
        SELECT source_key,count(*) FROM scan_assistance WHERE status<>'resolved' GROUP BY source_key
    """)).all())
    scoped_listings = read_shared_listings(conn)
    tagged_rows = tagged_buyer_rows(conn)
    buyer_matches = {(r["key"], r["source_key"]): r for r in tagged_rows}
    best_buyer = {}
    for row in tagged_rows:
        best_buyer.setdefault(row["key"], row)
    observed_evidence = evidence_stages(conn)
    route_checks = read_route_checks(conn)
    evaluated_at = conn.scalar(text("SELECT transaction_timestamp()"))
    chandigarh_health_pages = [
        p for p in by_source["gem"] if p["status"] == "completed" and p["completed_at"]
        and p["observation_count"] and p["page_key"].startswith("deep:regional-chandigarh-gmsh16:")
    ]
    by_key = {key: (group, label) for group, entries in REQUIRED.items() for key, label in entries}
    for key, source in sources.items():
        by_key.setdefault(key, ("Other registered sources", source["name"]))
    rows = []
    for key, (group, label) in by_key.items():
        source = sources.get(key)
        audit = audits.get(key, {})
        recent = activity.get(key, {})
        tenders = counts.get(key, {})
        pages = by_source[key]
        checked = [page for page in pages if page["completed_at"]]
        pagination = any(listing_position(key, p["page_key"], p["url"])[1] > 0 for p in checked)
        opt_in_source = key in DIRECT_OPT_IN_SOURCES
        direct_opt_in = bool(opt_in_source and source and source["direct_opt_in"])
        direct_enabled = bool(source and key in ADAPTERS
                              and source["status"] not in {"manual_only", "permission_required", "user_disabled"}
                              and (not opt_in_source or direct_opt_in))
        automation = ("user_disabled" if key == "aiims-jammu" or source and source["status"] == "user_disabled" else
                      "implemented" if direct_enabled else
                      "manual_only" if source and source["status"] == "manual_only" else "unimplemented")
        methods = defaultdict(list)
        for page in checked:
            methods[checked_method(key, page["page_key"])].append(page)
        parent_key, _, shared_method = SHARED_LISTINGS.get(key, (None, None, None))
        scoped = scoped_listings.get(key, {})
        shared = sources.get(parent_key) if key == "gmc-narnaul" or scoped else None
        health_check = chandigarh_health_pages[0] if key == "chandigarh-health" and chandigarh_health_pages else None
        if shared:
            tenders = scoped
        limits = []
        if scoped:
            limits.append(f"{scoped['observations']} saved observations explicitly identify this scope in the parent register.")
            if key in {"aiims-kichha", "hnb-base-hospital"}:
                limits.append("Site-specific active counts require a contractual destination and current legal evidence.")
        if health_check:
            limits.append("The GeM GMSH16 buyer query returned official results. Wider Chandigarh Health coverage remains unverified.")
        alternatives = alternative_routes(key, sources, route_checks, buyer_matches, evaluated_at)
        coverage_mode = ("opt_in" if opt_in_source else "direct" if direct_enabled else
                         "mirror" if alternatives or shared else "manual")
        buyer = best_buyer.get(key)
        if buyer:
            limits.append(f"{buyer['observations']} saved observations match the exact buyer scope through {buyer['source_key']}.")
        classification = audit.get("classification", "not_implemented")
        if classification not in CLASSIFICATIONS:
            classification = "not_implemented"
        if automation == "user_disabled":
            classification = "user_disabled"
        elif shared:
            classification = "automated_partial" if key in {"aiims-kichha", "hnb-base-hospital"} else "shared_publication"
        elif health_check and classification == "not_implemented":
            classification = "automated_partial"
        elif automation == "implemented":
            evidence_required = key in NEW_OR_EXPANDED_INSTITUTIONAL_ROUTES
            classification = ("automated_validated" if any(p["observation_count"] for p in checked)
                              and not recent.get("remaining_pages") and classification != "automated_partial"
                              and key != "bps-gmc"
                              and (not evidence_required or key in verified_original_sources)
                              else "automated_partial")
        elif automation == "manual_only" and classification == "not_implemented":
            classification = "manual_only"
        if buyer and classification in {"not_implemented", "manual_only", "shared_publication"}:
            classification = "shared_publication"
            if not shared and not checked:
                tenders = buyer
        last_success = (scoped.get("last_seen") if shared else
                        health_check["completed_at"] if health_check else
                        checked[0]["completed_at"] if checked else None)
        if buyer and (not last_success or buyer["last_seen"] > last_success):
            last_success = buyer["last_seen"]
        direct_pages = [p for (source_key, _), method_pages in route_checks.items()
                        if source_key == key for p in method_pages]
        held = [p for p in direct_pages if p["block_code"]]
        direct_restriction = (max(held, key=lambda p: p["started_at"])["block_code"] if held else None)
        if classification == "user_disabled":
            access_state = "user_disabled"
        elif direct_restriction:
            access_state = "partial" if any(not p["block_code"] for p in direct_pages) else "blocked"
        elif not last_success:
            access_state = "configured_unvalidated" if automation == "implemented" else classification
        elif last_success < evaluated_at - timedelta(days=7):
            access_state = "stale"
        elif checked and not any(p["observation_count"] for p in checked):
            access_state = "checked_empty"
        else:
            access_state = "observed"
        rows.append({
            "key": key, "name": label, "group": group, "registered": source is not None,
            "url": source["url"] if source else shared["url"] if shared else audit.get("url"),
            "automation": "shared_listing" if shared or health_check or (buyer and not checked and automation != "user_disabled") else automation,
            "classification": classification,
            "shared_with": parent_key if shared else "gem" if health_check else buyer["source_key"] if buyer and not checked else audit.get("shared_with"),
            "manual_check_date": audit.get("checked_date"),
            "unresolved_tasks": assistance.get(key, 0),
            "scan_scope": recent.get("mode"), "scan_started_at": recent.get("started_at"),
            "expected_pages": recent.get("expected_pages", 0), "completed_pages": recent.get("completed_pages", 0),
            "remaining_pages": recent.get("remaining_pages", 0),
            "can_resume": direct_enabled and bool(recent.get("can_resume")),
            "candidates": tenders.get("candidates", 0), "confirmed_equipment": tenders.get("confirmed_equipment", 0),
            "verified_active": tenders.get("verified_active", 0), "last_error": recent.get("last_error"),
            "next_action": recovery_action(classification, recent),
            "discovery_methods": [shared_method] if shared else discovery_methods(key),
            "method_checks": [{"method": method, "last_successful_validation": values[0]["completed_at"],
                               "pages_in_last_successful_scan": sum(p["scan_id"] == values[0]["scan_id"] for p in values)}
                              for method, values in methods.items()] + ([{
                                  "method": "GeM exact GMSH16 buyer search",
                                  "last_successful_validation": health_check["completed_at"],
                                  "pages_in_last_successful_scan": sum(
                                      p["scan_id"] == health_check["scan_id"] for p in chandigarh_health_pages),
                              }] if health_check else []),
            "pagination_observed": pagination,
            "document_route": key in AUTOMATIC_SOURCES, "primary_source_originals_saved": key in document_checks,
            "corrigendum_route": automation != "user_disabled" and (key == "gem" or key in INSTITUTION_LISTINGS.values()),
            "captcha_observed": key in {"hpmscl", "pgimer-chandigarh"} or any(p["error_code"] == "CAPTCHA_REQUIRED" for p in pages),
            "last_successful_validation": last_success,
            "capabilities": {
                "coverage_mode": coverage_mode, "direct_opt_in": direct_opt_in, "direct_enabled": direct_enabled,
                "official_url_identified": bool(source or shared or audit.get("url")),
                "search_configured": automation == "implemented" or bool(alternatives or shared or buyer),
                "buyer_scope_configured": bool(alternatives or shared or buyer),
                "listing_state": access_state,
                "current_restriction": direct_restriction,
                "last_successful_listing": last_success,
                "pagination_observed": pagination,
                "archive_pages_completed": sum(p["page_key"].startswith(("archive", "old-", "tender-archive", "quotation-archive"))
                                               for p in checked),
                "routes": alternatives,
                "tenders_with_evidence": observed_evidence.get(key, {}),
            },
            "limits": list(dict.fromkeys(limits
                + [p["scope_limit"] for p in checked[:8] if p["scope_limit"]]
                + ([source["detail"]] if source and source["detail"] else [])
                + ([audit["detail"]] if audit.get("detail") else []))),
        })
    return {"rows": rows, "totals": {"registered": sum(row["registered"] for row in rows),
            **{status: sum(row["classification"] == status for row in rows) for status in CLASSIFICATIONS}},
            "basis": "Page totals reflect the last planned scan for each source. Candidate totals count distinct saved tenders observed there. Document retrieval and legal checks are measured separately."}
