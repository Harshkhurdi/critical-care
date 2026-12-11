from critical_app import auto_verify_evidence
from critical_app.reviewed_gem_packages import (
    OBRA_LINKS, OBRA_ORIGINAL, OBRA_REFERENCE, RAIPUR_LINKS, RAIPUR_ORIGINAL, RAIPUR_REFERENCE,
)
from critical_app.reviewed_originals import HITES_JHAJJAR_2026, ICMR_VENTILATORS, matching_reviewed_original


def test_reviewed_original_requires_the_exact_document_and_tender():
    record = ICMR_VENTILATORS
    tender = {"source_key": record.source, "official_id": record.listing_id,
              "url": record.url, "verified_reference": None}
    step = {"kind": "document", "url": record.url}
    assert matching_reviewed_original(tender, step, record.digest) == record
    assert matching_reviewed_original(tender, step, "a" * 64) is None
    assert matching_reviewed_original(tender, {**step, "kind": "related"}, record.digest) is None
    assert matching_reviewed_original({**tender, "official_id": "other"}, step, record.digest) is None
    assert HITES_JHAJJAR_2026.per_lot_deadlines


def test_reviewed_gem_packages_gate_items_and_delivery_on_official_links(monkeypatch):
    results = {}
    monkeypatch.setattr(auto_verify_evidence, "official_package_links",
                        lambda conn, tender_id, digest, expected: results.get(digest, {}))
    parent = {"id": "existing-tender"}
    original = {"items": [], "destinations": []}
    resolve = auto_verify_evidence.reviewed_gem_package
    assert resolve(None, parent, original, OBRA_REFERENCE, OBRA_ORIGINAL) == original
    results.update({OBRA_ORIGINAL: OBRA_LINKS, RAIPUR_ORIGINAL: RAIPUR_LINKS})
    obra = resolve(None, parent, original, OBRA_REFERENCE, OBRA_ORIGINAL)
    assert [(i["category"], i["quantity"]) for i in obra["items"]] == [("INFUSION_PUMPS", 2)]
    assert obra["destinations"][0]["geography"]["status"] == "outside"
    assert obra["destinations"][0]["geography"]["state"] == "Uttar Pradesh"
    assert obra["destinations"][0]["item_description"] == obra["items"][0]["description"]
    raipur = resolve(None, parent, original, RAIPUR_REFERENCE, RAIPUR_ORIGINAL)
    assert [(i["category"], i["quantity"]) for i in raipur["items"]] == [("PATIENT_MONITORS", 20)]
    assert not raipur["destinations"]
