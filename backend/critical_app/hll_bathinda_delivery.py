"""Read the contractual delivery and monitoring scope of the HLL Bathinda package."""

from copy import deepcopy
from dataclasses import asdict
from hashlib import sha256
import re

import pymupdf

from critical_app.delivery_geography import classify_delivery
from critical_app.document_extract import PDF_EXTRACTION_LOCK

REFERENCE = "GEM/2025/B/6731967"
ORIGINAL_URL = "https://www.lifecarehll.com/file/download/reference/604541b9b9f266538ed001ea49fcc956hYOGfX8"
ORIGINAL_DIGEST = "42c2ea62a4daaba1371f8c54d501468e4739491c2f2a8c36d5c00730823bf81a"
ATC_URL = (
    "https://fulfilment.gem.gov.in/contract/slafds?fileDownloadPath=SLA_UPLOAD_PATH/2025/Sep/"
    "GEM_2025_B_6731967/CLM0010/ATC74_726e3fd5-1ad2-410a-a17d1758876438526_sourcing3.pdf"
)
ATC_DIGEST = "3fe32ab5a155e19e35b3b1ae14e266b3ddda5293b1f85e8322ad8f9f3009f84e"
BOQ_URL = (
    "https://mkp.gem.gov.in/uploaded_documents/51/16/877/OrderItem/BoqLineItemsDocument/2025/9/26/"
    "boq_item_sample_file_2025-09-26-14-05-08_95468c7347a1b86db57008878ef85d33.csv"
)
BOQ_DIGEST = "bcdd663fa3e52ad57ae020d8fc10efa75d073c5480dcfd1fda820b4cd22928f6"
TECHNICAL_URL = (
    "https://mkp.gem.gov.in/uploaded_documents/51/16/877/OrderItem/BoqDocument/2025/9/26/"
    "techspec_2025-09-26-14-05-08_ecadc502f58b7c4c05057415f06e08df.pdf"
)
TECHNICAL_DIGEST = "31769c23a0c39ee313b42599bad345bb722956509dca6d84f07d9e599102bcd4"
DELIVERY_DOCUMENTS = {ATC_URL: ATC_DIGEST}
MONITORING_DOCUMENTS = {BOQ_URL: BOQ_DIGEST, TECHNICAL_URL: TECHNICAL_DIGEST}
ADMINISTRATIVE_ADDRESS = "695012,HLL LIFECARE LTD, HLL BHAVAN, POOJAPURA, THIRUVANANTHAPURAM"
SECTION_P_LOCATION = "Page 61 · Section P"
SECTION_P = re.compile(r"\bSECTION P\s+CONSIGNEE ADDRESS\b", re.I)


def section_p_consignee(page_text):
    section = SECTION_P.search(page_text)
    if not section:
        return None
    lines = [" ".join(line.split()) for line in page_text[section.end():].splitlines() if line.strip()]
    if len(lines) != 5 or lines[0] != "Advanced Cancer Institute," or lines[3] != "Bathinda, Punjab,":
        return None
    address = " ".join(lines)
    geography = classify_delivery(address)
    if (geography.region_key, geography.district, geography.pin_code) != ("punjab", "Bathinda", "151001"):
        return None
    return address, geography


def hll_bathinda_delivery(findings, *, reference, original_digest, specifications, atc_blob):
    """Prove delivery using the protected original's exact buyer terms."""
    if (
        reference != REFERENCE or original_digest != ORIGINAL_DIGEST
        or findings.get("fields", {}).get("bid_reference", {}).get("value") != REFERENCE
        or specifications != DELIVERY_DOCUMENTS or not atc_blob or sha256(atc_blob).hexdigest() != ATC_DIGEST
    ):
        return None
    with PDF_EXTRACTION_LOCK, pymupdf.open(stream=atc_blob, filetype="pdf") as original:
        if len(original) < 61:
            return None
        contract_address = section_p_consignee(original[60].get_text())
    if not contract_address:
        return None
    address, geography = contract_address
    result = deepcopy(findings)
    original_destinations = result.get("destinations", [])
    result["package_base"] = {"items": result.get("items", []), "destinations": original_destinations}
    result["matched_purchase_specifications"] = dict(specifications)
    result["matched_hll_delivery_schedule"] = dict(specifications)
    result["fields"]["gem_administrative_consignee"] = {
        "value": ADMINISTRATIVE_ADDRESS,
        "location": "Pages 6–9 · GeM consignee rows",
    }
    result["destinations"] = [
        destination for destination in original_destinations
        if destination["address"] != ADMINISTRATIVE_ADDRESS
    ]
    result["destinations"].append({
        "address": address, "location": SECTION_P_LOCATION, "geography": asdict(geography),
        "district": geography.district, "state": geography.state, "pin_code": geography.pin_code,
        "consignee_name": "Advanced Cancer Institute", "evidence_url": ATC_URL, "evidence_digest": ATC_DIGEST,
        "excerpt": f"Contractual consignee address: {address}",
    })
    return result


def hll_bathinda_monitoring_review(specifications):
    """Return review evidence for the network stations without a confirmed monitor line."""
    if specifications != MONITORING_DOCUMENTS:
        return ()
    return (
        ("BOQ CSV · item 7", "Three central monitoring systems for ward and ICU.", BOQ_URL, BOQ_DIGEST),
        ("Technical specifications · page 7, item 7",
         "The network workstation supports at least ten patients and can control bedside monitors. "
         "The specifications identify the workstation and its components without a purchased bedside-monitor quantity.",
         TECHNICAL_URL, TECHNICAL_DIGEST),
    )
