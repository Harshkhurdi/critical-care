from hashlib import sha256
from pathlib import Path

import pymupdf
import pytest

from critical_app.document_extract import extract_document


AUCTION = "GEM/2026/R/775309"
PARENT = "GEM/2026/B/7966330"
PARENT_LINES = (
    f"Please refer to Bid document of {PARENT} for technical specification, terms &",
    "conditions and other details.",
)


def auction_pdf(*, number=AUCTION, parent_lines=PARENT_LINES, start="24-11-2026 11:00:00",
                end="25-11-2026 11:00:00", extra=()):
    lines = [
        f"RA Number: {number}", "Dated: 23-11-2026", "RA Document", "RA Details",
        "RA Start Date/Time", start, "RA End Date/Time", end,
        "Item Category: Syringe Pump", "Total Quantity: 4",
        "Bid End Date/Time: 25-11-2026 11:00:00", "Tender Status: Open",
        "Consignee Address: Shimla, Himachal Pradesh", "Auto Extension",
        "If any seller submits the offer price during last 15",
        "minutes of RA end time, then RA will be automatically",
        "extended for next 15 minutes from the last",
        "participation time. There is no limit on such RA",
        "extension cycle.", *parent_lines, *extra,
    ]
    with pymupdf.open() as pdf:
        page = pdf.new_page()
        page.insert_text((24, 32), "\n".join(lines), fontsize=9)
        return pdf.tobytes()


def test_reverse_auction_has_separate_schedule_and_parent_evidence():
    findings = extract_document(auction_pdf(), "pdf")
    assert findings["reverse_auction"]
    assert findings["items"] == findings["destinations"] == findings["notes"] == []
    assert findings["fields"] == {
        key: {"value": value, "location": "Page 1"}
        for key, value in {
            "bid_reference": AUCTION, "ra_parent_bid_reference": PARENT,
            "ra_scheduled_start": "24-11-2026 11:00:00",
            "ra_scheduled_end": "25-11-2026 11:00:00",
            "ra_auto_extension": "Automatic extension stated in the auction document",
        }.items()
    }
    assert findings["field_excerpts"]["ra_parent_bid_reference"] == " ".join(PARENT_LINES)
    assert "There is no limit" in findings["field_excerpts"]["ra_auto_extension"]


@pytest.mark.parametrize("overrides, field", [
    ({"number": PARENT}, "bid_reference"),
    ({"extra": ("RA Number: GEM/2026/R/775808",)}, "bid_reference"),
    ({"parent_lines": (f"The terms were discussed in {PARENT}.",)}, "ra_parent_bid_reference"),
    ({"extra": tuple(line.replace(PARENT, "GEM/2026/B/7991814") for line in PARENT_LINES)},
     "ra_parent_bid_reference"),
    ({"start": "31-11-2026 11:00:00"}, "ra_scheduled_start"),
    ({"end": "23-11-2026 11:00:00"}, "ra_scheduled_end"),
    ({"extra": ("RA End Date/Time", "26-11-2026 11:00:00")}, "ra_scheduled_end"),
])
def test_invalid_or_ambiguous_auction_fields_are_unverified(overrides, field):
    findings = extract_document(auction_pdf(**overrides), "pdf")
    assert findings["reverse_auction"]
    assert field not in findings["fields"]
    assert findings["notes"]


def test_ordinary_pdf_referencing_auction_retains_its_bid_evidence():
    with pymupdf.open() as pdf:
        page = pdf.new_page()
        page.insert_text((24, 32), f"Bid Number: {PARENT}\nItem Category: Syringe Pump")
        pdf.new_page().insert_text((24, 32), f"RA Number: {AUCTION}\nRA Document\nRA Details")
        findings = extract_document(pdf.tobytes(), "pdf")
    assert "reverse_auction" not in findings
    assert findings["fields"]["bid_reference"]["value"] == PARENT
    assert [item["description"] for item in findings["items"]] == ["Syringe Pump"]


@pytest.mark.parametrize("digest, auction, parent, start, end", [
    ("e170fa777d6ffa34ac599c013ddf223abf559f6e6d3eb7e6e63b44b462e8830b",
     AUCTION, PARENT, "24-11-2026 11:00:00", "25-11-2026 11:00:00"),
    ("421f2663ec1739642b51588e181757072db47586914e7c4ebece2b08ad22f004",
     "GEM/2026/R/775808", "GEM/2026/B/7991814", "24-11-2026 17:00:00", "25-11-2026 17:00:00"),
])
def test_retained_official_auction_covers(digest, auction, parent, start, end):
    path = Path(__file__).resolve().parents[2] / ".runtime/documents" / digest[:2] / digest
    if not path.is_file():
        pytest.skip("The retained official GeM auction cover is unavailable.")
    blob = path.read_bytes()
    assert sha256(blob).hexdigest() == digest
    findings = extract_document(blob, "pdf")
    assert findings["reverse_auction"]
    assert findings["items"] == findings["destinations"] == []
    fields = {key: field["value"] for key, field in findings["fields"].items()}
    assert fields == {
        "bid_reference": auction, "ra_parent_bid_reference": parent,
        "ra_scheduled_start": start, "ra_scheduled_end": end,
        "ra_auto_extension": "Automatic extension stated in the auction document",
    }
