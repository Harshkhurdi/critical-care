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


def test_historical_evidence_is_bound_to_exact_listing_and_deadline_page():
    from critical_app.reviewed_originals import HISTORICAL_ORIGINALS
    from critical_app.auto_verify_sources import indian_deadline, document_route
    from datetime import date
    jammu = [r for r in HISTORICAL_ORIGINALS if r.source == "aiims-jammu"]
    assert len(jammu) == 12
    assert len({r.digest for r in HISTORICAL_ORIGINALS}) == len(HISTORICAL_ORIGINALS)
    for record in HISTORICAL_ORIGINALS:
        if record.source == "aiims-jammu":
            from critical_app.adapters.aiims_jammu import document_route as archived_route
            assert archived_route(record.url) == (record.url, "pdf")
            assert document_route(record.url) is None
        else:
            assert document_route(record.url) == (record.url, "pdf")
        day, _ = indian_deadline(record.original_deadline)
        assert day and day < date(2026, 12, 11)
        tender = {"source_key": record.source, "official_id": record.listing_id,
                  "url": record.url, "verified_reference": None}
        step = {"kind": "document", "url": record.url}
        assert matching_reviewed_original(tender, step, record.digest) == record
        for field in ("url", "source_key", "official_id", "verified_reference"):
            assert matching_reviewed_original({**tender, field: "other"}, step, record.digest) is None
        assert matching_reviewed_original(tender, {**step, "url": record.url + "1"}, record.digest) is None
    assert all(not r.lines and not r.destination and "handwritten date" in r.deadline_page for r in jammu)
    karnal = next(r for r in HISTORICAL_ORIGINALS if r.listing_id == "d242cddbebc968ef")
    assert karnal.lines == (("Defibrillator with recorder and Monitor", "DEFIBRILLATORS", 20),)
    assert karnal.deadline_page.startswith("Page 5") and karnal.delivery_page.startswith("Page 4")
    assert all(not r.destination for r in HISTORICAL_ORIGINALS if r.source == "hll")
