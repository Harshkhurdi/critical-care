"""Fields independently reviewed in two protected official procurement originals."""

from dataclasses import dataclass


@dataclass(frozen=True)
class ReviewedOriginal:
    source: str
    listing_id: str
    url: str
    digest: str
    reference: str
    first_page: str
    published: str
    original_deadline: str
    delivery_page: str
    destination: str
    delivery_clause: str
    lines: tuple[tuple[str, str, int], ...]
    per_lot_deadlines: bool = False


ICMR_VENTILATORS = ReviewedOriginal(
    "icmr",
    "9b9852a7954d444a",
    "https://www.icmr.gov.in/icmrobject/custom_data/1703069756_final_tender_23102023.pdf",
    "a139d73186fface2834c6f6446df02917c0ec89e5888f075b76227264930545f",
    "GEM/2023/B/3980221",
    "Page 1 · Bid Details",
    "23-10-2023",
    "13-11-2023 13:00:00",
    "Page 6 · Consignee schedule",
    "462038, Raisen Bypass Road, Karond, Bhopal, Madhya Pradesh",
    "Consignees/Reporting Officer and Quantity. Raisen Bypass Road, Karond, Bhopal.",
    (("ICU Ventilator (Q3)", "VENTILATORS", 9),),
)

HITES_JHAJJAR_2026 = ReviewedOriginal(
    "hites",
    "HITES/PCD/NCI AIIMS/Equip-III/26-27",
    "https://api.hllhites.com/data/HITES/2026/September/ContentDocs/"
    "TF_ID_17897141807638ojhWNZ56Ykf5bq/BMTEQUIP3.pdf",
    "e7ad17bab0269a8be67e93e49f3c8be2060026c1306198c8e975ad87223e1e1c",
    "HITES/PCD/NCI AIIMS/Equip-III/26-27",
    "Page 3 · Notice Inviting Bids",
    "14.09.2026",
    "15.10.2026 01:00 PM",
    "Page 3 · Notice Inviting Bids and lot schedule",
    "National Cancer Institute-AIIMS, Jhajjar, Haryana",
    "Supply, Installation, Testing and Commissioning of the below-mentioned item at National Cancer Institute-AIIMS, Jhajjar, Haryana.",
    (
        ("High end Multipara Monitor with Electronic Data Management System (2026_HITE_290734_3)", "PATIENT_MONITORS", 15),
        ("ICU Ventilator with Automatic Closed-loop Weaning with PAV (2026_HITE_290734_4)", "VENTILATORS", 10),
    ),
    per_lot_deadlines=True,
)

REVIEWED_ORIGINALS = {record.digest: record for record in (ICMR_VENTILATORS, HITES_JHAJJAR_2026)}


def matching_reviewed_original(tender, step, digest):
    record = REVIEWED_ORIGINALS.get(digest)
    if (
        record
        and step["kind"] == "document"
        and step["url"] == record.url
        and tender["url"] == record.url
        and tender["source_key"] == record.source
        and tender["official_id"] == record.listing_id
        and tender["verified_reference"] in {None, record.reference}
    ):
        return record
    return None
