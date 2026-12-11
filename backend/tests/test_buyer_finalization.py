from hashlib import sha256
from pathlib import Path

import pymupdf
import pytest

from critical_app.document_extract import extract_document


REFERENCE = "GEM/2026/B/8005002"
ORIGINAL = "https://bidplus.gem.gov.in/showbidDocument/9856752"
CORRIGENDUM_PATH = "/bidding/buyer/showcorrigendumpdf/4735888/9856752"
CORRIGENDUM_URL = "https://bidplus.gem.gov.in" + CORRIGENDUM_PATH
CORRIGENDUM_SHA = "8a693a55f61bea835fabc3586dbb49ae0c2892feafd83f9e3f750b10fc5c6368"
OLDER_PRINT_SHA = "9d7cb03d284b1cf367121dc38fa866067211e922d745f5b0ad0b90665f3ccead"
NEWER_PRINT_SHA = "f1ffff9fa3f6178ea63d66252e399e652f71b62fd32b839b40cddedc28415998"


def buyer_print(original=ORIGINAL, corrigendum=CORRIGENDUM_URL, closing="07-12-2026 11:00:00"):
    with pymupdf.open() as pdf:
        first = pdf.new_page()
        first.insert_text((30, 50), "\n".join([
            "HOME (HTTPS://MKP.GEM.GOV.IN/DASHBOARD) / BID FINALIZATION",
            "Corrigendum Details",
            "Bid Status: Active",
            "Quantity: 109",
            "Bid Start Date / Time: 26-10-2026 11:14:46",
            f"Bid End Date / Time: {closing}",
            "Bid Opening Date / Time: 08-12-2026 11:00:00",
            f"Bid Number: {REFERENCE} (/showbidDocument/9856752)",
            "Buyer Details",
        ]))
        first.insert_link({"kind": pymupdf.LINK_URI, "from": first.search_for(REFERENCE)[0], "uri": original})
        second = pdf.new_page()
        second.insert_text((30, 50), "\n".join([
            "Modified On: 2026-11-16 10:44:09",
            "Bid extended to 2026-12-07 11:00:00",
            "Bid Opening Date : 2026-12-08 11:00:00",
            "Modified On: 2026-11-04 12:04:16",
            "Hash Value (Algorithm - SHA256):",
            CORRIGENDUM_SHA,
            "Download",
            f"({CORRIGENDUM_PATH})",
            "Modified On: 2026-11-04 12:02:36",
            "Bid extended to 2026-11-17 11:00:00",
            "Bid Opening Date : 2026-11-18 11:00:00",
            "WEB INFO",
            "Terms of Use",
        ]))
        second.insert_link({"kind": pymupdf.LINK_URI, "from": second.search_for(CORRIGENDUM_PATH)[0], "uri": corrigendum})
        return pdf.tobytes()


def test_buyer_print_separates_material_hash_and_history_from_effective_fields():
    findings = extract_document(buyer_print(), "pdf")
    assert not any(findings[key] for key in ("items", "fields", "destinations", "notes"))
    result = findings["buyer_finalization"]
    assert result["reference"] == REFERENCE and result["original_url"] == ORIGINAL
    assert result["displayed_status"] == "Active" and result["quantity"] == 109
    assert (result["closing"], result["opening"]) == ("2026-12-07 11:00:00", "2026-12-08 11:00:00")
    assert [entry["kind"] for entry in result["history"]] == ["extension", "material", "extension"]
    assert result["history"][1] == {
        "kind": "material", "issued": "2026-11-04 12:04:16", "digest": CORRIGENDUM_SHA,
        "url": CORRIGENDUM_URL, "location": "Page 2",
    }


@pytest.mark.parametrize("changes", [
    {"original": ORIGINAL.replace("9856752", "9856753")},
    {"corrigendum": CORRIGENDUM_URL.replace("gem.gov.in", "gem.gov.in.invalid")},
    {"closing": "06-12-2026 11:00:00"},
])
def test_buyer_print_requires_both_exact_official_links_and_matching_latest_dates(changes):
    assert "buyer_finalization" not in extract_document(buyer_print(**changes), "pdf")


def retained_pdf(digest):
    path = Path(__file__).resolve().parents[2] / ".runtime/documents" / digest[:2] / digest
    if not path.is_file():
        pytest.skip("The retained official Rishikesh PDF is unavailable.")
    blob = path.read_bytes()
    assert sha256(blob).hexdigest() == digest
    return blob


def test_retained_rishikesh_prints_corroborate_the_exact_c3_attachment():
    older, newer = [extract_document(retained_pdf(digest), "pdf")["buyer_finalization"]
                    for digest in (OLDER_PRINT_SHA, NEWER_PRINT_SHA)]
    assert older["closing"] == "2026-11-17 11:00:00"
    assert newer["closing"] == "2026-12-07 11:00:00"
    assert [entry for entry in older["history"] if entry["kind"] == "material"] == [newer["history"][1]]
    assert newer["history"][1]["digest"] == CORRIGENDUM_SHA
    cover = extract_document(retained_pdf(CORRIGENDUM_SHA), "pdf")
    assert cover["fields"]["publication_date"] == {"value": "04-11-2026", "location": "Page 1"}
    assert not cover["items"] and not cover["destinations"]
    assert cover["amendment"]["identifier"] == REFERENCE + "-C3"
    assert cover["amendment"]["superseding_terms"]
    assert cover["amendment"]["attachments"] == [{
        "location": "Page 1",
        "url": "https://fulfilment.gem.gov.in/contract/slafds?fileDownloadPath=SLA_UPLOAD_PATH/2026/Nov/"
               "GEM_2026_B_8005002/CLM0010/244366merg_e66207f8-26d3-442b-9a0a1793773994647_jao-equipmentstore.pdf",
    }]
