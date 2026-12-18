"""Checksum-bound interpretation of purchased lines with separately published specifications."""

from copy import deepcopy


VIJAYPUR_REFERENCE = "GEM/2026/B/8249367"
VIJAYPUR_ORIGINAL = "7409712958764275e2bdd9d69dc49ff5a03f65a0c72f4a63781498c66389cc78"
VIJAYPUR_SPECIFICATION = "68101fedcf5bafd6a58738875df50d264b54378be0d176e1623faae1088fb94e"
_SPEC_DIRECTORY = (
    "https://mkp.gem.gov.in/catalog_data/catalog_support_document/buyer_documents/6406566/54/78/703/"
    "CatalogAttrs/SpecificationDocument/2026/11/5/"
)
VIJAYPUR_SPEC_URLS = (
    _SPEC_DIRECTORY + "specs_2026-11-05-15-54-06_a7a0185e693fab97b265750436488b8b.pdf",
    _SPEC_DIRECTORY + "specs_2026-11-05-15-57-42_1a6b043adf18382988526b97b48da730.pdf",
)
VIJAYPUR_ITEM = "Automated Integrated ICU Monitoring And Charting System"
VIJAYPUR_SPEC_EXCERPT = "Technical Specifications of High End Multi Para Monitors w. Transport Module. Clause 1 requires an advanced high-end modular patient monitor."


def without_package_binding(findings):
    """Rebuild from extraction facts before rechecking tender-scoped document associations."""
    if base := findings.get("reviewed_original_base"):
        findings = {**findings, **base}
        findings.pop("reviewed_original_base")
    if "matched_purchase_specifications" not in findings:
        return findings
    original = deepcopy(findings)
    original.pop("matched_purchase_specifications")
    if "matched_hll_delivery_schedule" in original:
        original.pop("matched_hll_delivery_schedule")
        base = original.pop("package_base")
        original["items"], original["destinations"] = base["items"], base["destinations"]
        original["fields"].pop("gem_administrative_consignee", None)
        return original
    original["items"] = [item for item in original["items"] if item["description"] != VIJAYPUR_ITEM]
    for destination in original.get("destinations", []):
        if destination.get("item_description") != VIJAYPUR_ITEM:
            continue
        for key in ("item_description", "item_location", "item_declared_quantity"):
            destination.pop(key, None)
        destination["excerpt"] = destination["excerpt"].removeprefix(f"{VIJAYPUR_ITEM} (21 set) | ")
    return original


def vijaypur_purchase(findings, *, reference, original_digest, specifications):
    if (reference != VIJAYPUR_REFERENCE or original_digest != VIJAYPUR_ORIGINAL
            or specifications != dict.fromkeys(VIJAYPUR_SPEC_URLS, VIJAYPUR_SPECIFICATION)):
        return None
    result = deepcopy(findings)
    allocations = [d for d in result.get("destinations", []) if d.get("location") == "Page 6"
                   and d.get("row") == 1 and d.get("quantity") == 21 and d.get("delivery_days") == 90
                   and d.get("pin_code") == "181134" and "vijaypur" in d["address"].casefold()]
    if len(allocations) != 1 or allocations[0].get("quantity_kind") == "service_equipment":
        return None
    if result.get("items"):
        return None
    allocation = allocations[0]
    allocation.update(item_description=VIJAYPUR_ITEM, item_location="Page 6", item_declared_quantity=21)
    allocation["excerpt"] = f"{VIJAYPUR_ITEM} (21 set) | {allocation['excerpt']}"
    result["items"] = [{"description": VIJAYPUR_ITEM, "category": "PATIENT_MONITORS", "quantity": 21,
                        "unit": "set", "location": "Page 6 · linked specification page 1"}]
    result["matched_purchase_specifications"] = dict(specifications)
    return result
