"""Exact HLL purchase-line and consignee evidence crosschecked against the issued BOQ."""

from copy import deepcopy
from dataclasses import asdict

from critical_app.delivery_geography import classify_delivery


HLL_HP_REFERENCE = "GEM/2026/B/8315522"
HLL_HP_ORIGINAL_URL = "https://bidplus.gem.gov.in/showbidDocument/10213965"
HLL_HP_ISSUER_MIRROR = (
    "https://www.lifecarehll.com/file/download/reference/637489250d6a28176d466c0aa567e65bhYWCeXk"
)
HLL_HP_ORIGINAL = "c95576ac64e0501bf7ef513a9b8242d9f34ed19f887e7a1baf20e86bd30430b9"
HLL_HP_ATC_URL = (
    "https://fulfilment.gem.gov.in/contract/slafds?fileDownloadPath=SLA_UPLOAD_PATH/2026/Nov/"
    "GEM_2026_B_8315522/CLM0010/ATC97_dfe2d5c8-960a-4b0c-8efa1795605482761_sourcing3.pdf"
)
HLL_HP_ATC = "76ec6932eccc5be9018d5ac07cf63bf4eb4bd2048d1cf114e20a7183b0a7015a"
HLL_HP_BOQ_URL = (
    "https://mkp.gem.gov.in/uploaded_documents/51/16/877/OrderItem/BoqLineItemsDocument/2026/11/25/"
    "boq_item_sample_file_2026-11-25-16-40-50_ad5282ebb7a9bb8b38d3c3b8fdaa902a.csv"
)
HLL_HP_BOQ = "d44f38631720ffd6f28e52bf65f8506bea078b957f228cd2d6d4cce3ee7e51b8"
HLL_HP_SPECIFICATIONS = {HLL_HP_ATC_URL: HLL_HP_ATC, HLL_HP_BOQ_URL: HLL_HP_BOQ}
HLL_HP_PURCHASE_LOCATION = "Page 22 · Section E"
HLL_HP_DELIVERY_LOCATION = "Page 64 · Section P"
HLL_HP_PORTAL_CONSIGNEE = "695012,HLL LIFECARE LTD, HLL BHAVAN, POOJAPURA, THIRUVANANTHAPURAM"
HLL_HP_PORTAL_CONSIGNEE_LOCATION = "Pages 8–14 · GeM consignee rows"

SITES = ("KNH Shimla", "CH Sunder Nagar", "RH Una", "CH Nurpur")
# ATC pages 22 and 64 use the same numbered rows as the CSV. Each quantity is
# the documented BOQ total, followed by the four allocations in ATC column order.
PURCHASE_LINES = (
    (1, "Infusion Pump", "INFUSION_PUMPS", 25, (10, 10, 0, 5)),
    (2, "Defibrillator", "DEFIBRILLATORS", 10, (3, 3, 1, 3)),
    (4, "Patient Monitor With Neonal Probe", "PATIENT_MONITORS", 21, (3, 6, 0, 12)),
    (5, "Patient Monitor With NIBP, EtCO2", "PATIENT_MONITORS", 12, (6, 4, 0, 2)),
    (6, "Multipara Bedside Monitors (invasive)", "PATIENT_MONITORS", 17, (3, 5, 5, 4)),
    (8, "Multipara Bedside Monitors (non-invasive)", "PATIENT_MONITORS", 35, (10, 5, 0, 20)),
    (9, "Patient Monitor", "PATIENT_MONITORS", 9, (0, 4, 0, 5)),
    (10, "High End Patient Monitor", "PATIENT_MONITORS", 5, (0, 2, 1, 2)),
    (11, "Syringe Pump", "INFUSION_PUMPS", 30, (0, 20, 0, 10)),
)


def hll_hp_purchase(findings, *, reference, original_digest, specifications):
    """Apply the reviewed allocations only to the exact original and both linked sources."""
    fields = findings.get("fields", {})
    if (
        reference != HLL_HP_REFERENCE or original_digest != HLL_HP_ORIGINAL
        or fields.get("bid_reference", {}).get("value") != HLL_HP_REFERENCE
        or specifications != HLL_HP_SPECIFICATIONS
    ):
        return None

    result = deepcopy(findings)
    result["package_base"] = deepcopy(findings.get("package_base", {
        "items": findings.get("items", []), "destinations": findings.get("destinations", []),
    }))
    result["matched_hll_delivery_schedule"] = dict(specifications)
    result["matched_purchase_specifications"] = dict(specifications)
    result["fields"]["gem_administrative_consignee"] = {
        "value": HLL_HP_PORTAL_CONSIGNEE, "location": HLL_HP_PORTAL_CONSIGNEE_LOCATION,
    }
    items, destinations = [], []
    evidence = {"evidence_url": HLL_HP_ATC_URL, "evidence_digest": HLL_HP_ATC}
    for row, description, category, total, allocations in PURCHASE_LINES:
        item_location = f"{HLL_HP_PURCHASE_LOCATION} · row {row}"
        items.append({"description": description, "category": category, "quantity": total, "unit": "pieces",
                      "location": item_location, **evidence})
        for site, quantity in zip(SITES, allocations, strict=True):
            if not quantity:
                continue
            # The project’s state is explicit on the same buyer-issued ATC.
            address = f"{site}, Himachal Pradesh"
            geography = classify_delivery(address)
            destinations.append({
                "address": address, "consignee_name": site, "location": f"{HLL_HP_DELIVERY_LOCATION} · row {row}",
                "geography": asdict(geography), "district": geography.district, "state": geography.state,
                "quantity": quantity, "delivery_days": 45, "row": row,
                "item_description": description, "item_location": item_location, "item_declared_quantity": total,
                "excerpt": f"{description} | {site}: {quantity} | Total Qty: {total}", **evidence,
            })
    result["items"] = items
    result["destinations"] = destinations
    return result
