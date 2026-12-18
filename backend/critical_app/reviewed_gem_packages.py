"""Match official package lines across a GeM original and its exact linked files."""

OBRA_REFERENCE = "GEM/2026/B/8339337"
OBRA_ORIGINAL = "9d8254208893ceca47964994716e181d2bc9213fc5036e36090072b84f402fe3"
OBRA_SPEC = (
    "https://mkp.gem.gov.in/uploaded_documents/51/16/877/OrderItem/BoqDocument/2026/12/1/"
    "tech_gem_upload_2026-12-01-19-02-09_d43e35767dc23c48c9da25bec1b55c19.pdf"
)
OBRA_BOQ = (
    "https://mkp.gem.gov.in/uploaded_documents/51/16/877/OrderItem/BoqLineItemsDocument/2026/12/1/"
    "boq_2026-12-01-19-02-09_5d9deaa5fee645136520314630c1ebc6.csv"
)
OBRA_TERMS = (
    "https://fulfilment.gem.gov.in/contract/slafds?fileDownloadPath=SLA_UPLOAD_PATH/2026/Dec/"
    "GEM_2026_B_8339337/CLM0010/ATC_F_bff54f4b-edea-462d-bbc61796132127081_ee_pd1_btps_obra.pdf"
)
OBRA_LINKS = {
    OBRA_SPEC: "5b1f569dc64675a68a674fae68a0506109e8e1b3c3c347129d7a03e1e82814e2",
    OBRA_BOQ: "ab5550be3db20d71a94f77c8dda859a4fd0612ce40215c72139d293f80dde007",
    OBRA_TERMS: "fc077008a8d1f932d1c4f335be7ce3ece546a98ab4da8691f26ef87ad232ef28",
}
OBRA_ITEM = {
    "description": "Syringe infusion pump (Med Equipment 10)",
    "category": "INFUSION_PUMPS", "quantity": 2, "unit": "units",
    "location": "Specification page 1, item 10 · BOQ line 10 · original pages 7–8",
    "evidence_url": OBRA_SPEC, "evidence_digest": OBRA_LINKS[OBRA_SPEC],
}

RAIPUR_REFERENCE = "GEM/2026/B/8226900"
RAIPUR_ORIGINAL = "157ccf71d63d8a75b60ee87e19808eaa5203f5037e684afb7072a40517d8ba1e"
RAIPUR_TERMS = (
    "https://fulfilment.gem.gov.in/contract/slafds?fileDownloadPath=SLA_UPLOAD_PATH/2026/Nov/"
    "GEM_2026_B_8226900/CLM0010/LOBmoni_ff45d498-d2a9-4128-a6191793545306906_storesofficercentral.docx"
)
RAIPUR_LINKS = {RAIPUR_TERMS: "552745f414c4c9cae18443e8afb9c5c4b58ba63c302a6666826b483990869f9f"}
RAIPUR_ITEM = {
    "description": "High-end multiparameter modular patient monitor",
    "category": "PATIENT_MONITORS", "quantity": 20, "unit": "units",
    "location": "Buyer terms · Annexure A, Technical Specification",
    "evidence_url": RAIPUR_TERMS, "evidence_digest": RAIPUR_LINKS[RAIPUR_TERMS],
}

PUDUCHERRY_REFERENCE = "GEM/2026/B/8335727"
PUDUCHERRY_ORIGINAL = "f24ba829e0e2d01c3a116386ce59915eb04fdb825b3d0da04bd598d021bb3a48"
SMGS_CONSUMABLES_REFERENCE = "GEM/2026/B/8307551"
SMGS_CONSUMABLES_ORIGINAL = "231386fb664134d1642fa4b7185b3aad275167e761777b93a2e6ec3076bc2269"
REVIEWED_GEM_DELIVERY = {
    RAIPUR_REFERENCE: RAIPUR_ORIGINAL, PUDUCHERRY_REFERENCE: PUDUCHERRY_ORIGINAL,
    SMGS_CONSUMABLES_REFERENCE: SMGS_CONSUMABLES_ORIGINAL,
}


def puducherry_delivery(findings):
    allocations = findings.get("destinations", [])
    schedule = [row for row in allocations if row["location"] == "Page 5"]
    if (len(schedule) != 2
            or {(row["pin_code"], row["quantity"], row["geography"]["status"])
                for row in schedule} != {("609602", 3, "outside"), ("605009", 4, "outside")}):
        return findings
    retained = [row for row in allocations if not (
        row["location"] == "Page 3" and row["address"] == "मा�ा /" and row["quantity"] is None
    )]
    if len(retained) != len(allocations) - 1:
        return findings
    items = findings.get("items", [])
    if (len(items) != 1 or items[0]["description"] != "Volumetric Infusion Pump (Q2)"
            or items[0]["category"] != "INFUSION_PUMPS"):
        return findings
    item = {**items[0], "quantity": 7, "unit": "units", "location": "Pages 1 and 5"}
    retained = [{**row, "item_description": item["description"], "item_location": item["location"],
                 "item_declared_quantity": 7} for row in retained]
    return {**findings, "items": [item], "destinations": retained, "reviewed_delivery_geography": True,
            "reviewed_original_base": {"items": items, "destinations": allocations}}
