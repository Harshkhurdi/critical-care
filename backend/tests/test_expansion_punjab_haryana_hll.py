from hashlib import sha256

import pymupdf

from critical_app import hll_bathinda_delivery as bathinda
from critical_app.reviewed_purchase_packages import without_package_binding


SECTION_P_TEXT = (
    "59\nSECTION P\nCONSIGNEE ADDRESS\nAdvanced Cancer Institute,\n"
    "B-15, Industrial Growth Centre,\nMansa road, Ganpati Enclave,\n"
    "Bathinda, Punjab,\nIndia – 151 001\n"
)


def test_bathinda_contract_address_requires_the_actual_consignee_section():
    address, geography = bathinda.section_p_consignee(SECTION_P_TEXT)
    assert "Advanced Cancer Institute" in address
    assert (geography.region_key, geography.district, geography.pin_code) == ("punjab", "Bathinda", "151001")
    assert bathinda.section_p_consignee("SECTION B\nConsignee Address ... 59") is None
    assert bathinda.section_p_consignee(SECTION_P_TEXT.replace("Bathinda, Punjab,", "Poojapura, Kerala,")) is None


def test_bathinda_does_not_bind_unlinked_or_mismatched_documents(monkeypatch):
    with pymupdf.open() as document:
        for _ in range(61):
            document.new_page()
        document[60].insert_text((70, 100), SECTION_P_TEXT)
        blob = document.tobytes()
    test_digest = sha256(blob).hexdigest()
    # Exercise extraction with the documented text as a PDF. The source bytes
    # and actual published checksums are checked separately in the live report.
    monkeypatch.setattr(bathinda, "ATC_DIGEST", test_digest)
    monkeypatch.setattr(bathinda, "DELIVERY_DOCUMENTS", {bathinda.ATC_URL: test_digest})
    base = {
        "fields": {"bid_reference": {"value": bathinda.REFERENCE, "location": "Page 1"}},
        "items": [],
        "destinations": [{"address": bathinda.ADMINISTRATIVE_ADDRESS}],
    }
    inputs = {
        "reference": bathinda.REFERENCE,
        "original_digest": bathinda.ORIGINAL_DIGEST,
        "specifications": bathinda.DELIVERY_DOCUMENTS,
        "atc_blob": blob,
    }
    enriched = bathinda.hll_bathinda_delivery(base, **inputs)
    assert len(enriched["destinations"]) == 1
    assert enriched["destinations"][0]["evidence_digest"] == test_digest
    assert enriched["destinations"][0]["geography"]["region_key"] == "punjab"
    assert enriched["items"] == []
    assert without_package_binding(enriched) == base
    assert bathinda.hll_bathinda_delivery(base, **{**inputs, "specifications": {}}) is None
    assert bathinda.hll_bathinda_delivery(base, **{**inputs, "atc_blob": b"unmatched"}) is None
    assert bathinda.hll_bathinda_delivery(base, **{**inputs, "original_digest": "another_bid"}) is None


def test_bathinda_monitoring_scope_retains_boq_and_technical_provenance():
    boq, specification = bathinda.hll_bathinda_monitoring_review(bathinda.MONITORING_DOCUMENTS)
    assert boq == ("BOQ CSV · item 7", "Three central monitoring systems for ward and ICU.",
                   bathinda.BOQ_URL, bathinda.BOQ_DIGEST)
    assert "without a purchased bedside-monitor quantity" in specification[1]
    assert specification[2:] == (bathinda.TECHNICAL_URL, bathinda.TECHNICAL_DIGEST)
    assert not bathinda.hll_bathinda_monitoring_review({bathinda.BOQ_URL: bathinda.BOQ_DIGEST})
