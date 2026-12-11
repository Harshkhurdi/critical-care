from critical_app.auto_verify_sources import document_route
from critical_app.jkmscl_covers import cover_evidence


def test_jkmscl_bid_cover_separates_submission_and_opening():
    fields, items = cover_evidence("""JAMMU AND KASHMIR MEDICAL SUPPLIES CORPORATION LTD.
        Supply and Installation of Multichannel Monitor (200 Nos)
        BID REFERENCE : JKMSCL/Criticalcare/2025-26/New/02
        LAST DATE FOR SALE OF BIDDING DOCUMENT : 27.05.2026 upto 11.00 A.M
        LAST DATE AND TIME FOR SUBMISSION OF BIDS : 27.05.2026 upto 11.00 A.M
        TIME AND DATE OF OPENING OF BIDS : 27.05.2026 at 11.15 A.M""")
    assert fields["bid_reference"]["value"] == "JKMSCL/Criticalcare/2025-26/New/02"
    assert fields["submission_deadline"]["value"] == "27-05-2026 11:00:00"
    assert [(item["category"], item["quantity"]) for item in items] == [("PATIENT_MONITORS", 200)]


def test_jkmscl_direct_route_is_limited_to_safe_first_party_pdf_links():
    valid = "https://www.jkmsclbusiness.com/pdf/monitor.pdf"
    assert document_route(valid) == (valid, "pdf")
    assert document_route(valid + "?download=1") is None
    assert document_route(valid.replace("/pdf/", "/pdf/../")) is None
    assert document_route(valid.replace("/pdf/", "/photos/")) is None
