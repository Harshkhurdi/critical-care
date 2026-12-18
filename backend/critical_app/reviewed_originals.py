"""Fields independently reviewed in protected official procurement originals."""

from dataclasses import dataclass

from .reviewed_pgimer import BINDINGS as PGIMER
from .reviewed_punjab_haryana import BINDINGS as PUNJAB_HARYANA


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
    deadline_page: str = ""
    item_page: str = ""
    scope_note: str = ""
    delivery_days: int | None = None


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

# Only the exact protected original may supply a visually read field. No
# handwriting, buyer address or unlinked BOQ is generalized to another listing.
HISTORICAL_ORIGINALS = (
    *(ReviewedOriginal(**fields) for fields in PUNJAB_HARYANA),
    ReviewedOriginal(
        "aiims-jammu", "Final-CFQ-Neurosurgery-1.pdf",
        "https://www.aiimsjammu.edu.in/wp-content/uploads/2026/04/Final-CFQ-Neurosurgery-1.pdf",
        "961f56bd9292779034eb1b157a9605e6f066b196de53efc2d10e45e03d106e29",
        "AIIMS/JMU/BOO/2025-26/LP/61", "Page 1 · Call for Quotation",
        "06/04/2026", "21/04/2026 03:00 PM",
        "", "", "",
        (),
        deadline_page="Page 2 · clause 3, handwritten date and printed 03:00 PM",
        scope_note="Aneurysm clips and applicators. Printed purchase lines reviewed separately from the handwritten submission date.",
    ),
    ReviewedOriginal(
        "aiims-jammu", "New-Doc-06-02-2026-10.48-1.pdf",
        "https://www.aiimsjammu.edu.in/wp-content/uploads/2026/06/New-Doc-06-02-2026-10.48-1.pdf",
        "6cf719101d23c4f33296cfb9d9aa5357ab843b9449224b83abcd8048bfe297f2",
        "AIIMS/JMU/BOO/2026-27/LP/65", "Page 1 · Call for Quotation",
        "16/06/2026", "30/06/2026 03:00 PM",
        "", "", "",
        (),
        deadline_page="Page 2 · clause 6, handwritten date and printed 03:00 PM",
        scope_note="Orthodontic kits and accessories. Printed purchase lines reviewed separately from the handwritten submission date.",
    ),
    ReviewedOriginal(
        "aiims-jammu", "CTVS-CFQ.pdf",
        "https://www.aiimsjammu.edu.in/wp-content/uploads/2026/06/CTVS-CFQ.pdf",
        "3a31a86b7af919354d0f0bb6126d54d5a4c17337993f2a9e611f7de6931a0bd8",
        "AIIMS/JMU/BOO/2026-27/LP/64", "Page 1 · Call for Quotation",
        "08/06/2026", "22/06/2026 03:00 PM",
        "", "", "",
        (),
        deadline_page="Page 2 · clause 6, handwritten date and printed 03:00 PM",
        scope_note="Surgical loupe. Printed purchase lines reviewed separately from the handwritten submission date.",
    ),
    ReviewedOriginal(
        "aiims-jammu", "CFQ-Surgical-Gastro.pdf",
        "https://www.aiimsjammu.edu.in/wp-content/uploads/2026/06/CFQ-Surgical-Gastro.pdf",
        "7b0ac91afe209cbb09ef55d7500272e9c75b0ac7d2fddc95cbcd528d0bc168a9",
        "AIIMS/JMU/BOO/2026-27/LP/66", "Page 1 · Call for Quotation",
        "19/06/2026", "03/07/2026 03:00 PM",
        "", "", "",
        (),
        deadline_page="Page 2 · clause 6, handwritten date and printed 03:00 PM",
        scope_note="Laparoscopic vascular instruments. Printed purchase lines reviewed separately from the handwritten submission date.",
    ),
    ReviewedOriginal(
        "aiims-jammu", "Final-CFQ-Crdiology.pdf",
        "https://www.aiimsjammu.edu.in/wp-content/uploads/2026/03/Final-CFQ-Crdiology.pdf",
        "07130e5f8add3279612c434e176e05ec5dc6199f0f798ac05f9ef345b60efd14",
        "AIIMS/JMU/BOO/2025-26/LP/59", "Page 1 · Call for Quotation",
        "16/03/2026", "30/03/2026 03:00 PM",
        "", "", "",
        (),
        deadline_page="Page 3 · clause 3, handwritten date and printed 03:00 PM",
        scope_note="Cath lab consumables, including syringes without pumps. Printed purchase lines reviewed separately from the handwritten submission date.",
    ),
    ReviewedOriginal(
        "aiims-jammu", "Final-CFQ-1.pdf",
        "https://www.aiimsjammu.edu.in/wp-content/uploads/2026/04/Final-CFQ-1.pdf",
        "b9a6fbb18af25053d4646510e88ee51bd7cf87b4e3c43921bce078844ab373d9",
        "AIIMS/JMU/BOO/2026-27/LP/36(1)", "Page 3 · Call for Quotation",
        "09/04/2026", "24/04/2026 03:00 PM",
        "", "", "",
        (),
        deadline_page="Page 3 · clause 3, handwritten date and printed 03:00 PM",
        scope_note="ABG analyser with accessories. Printed purchase lines reviewed separately from the handwritten submission date.",
    ),
    ReviewedOriginal(
        "aiims-jammu", "CFQ-Burns-and-Plastic.pdf",
        "https://www.aiimsjammu.edu.in/wp-content/uploads/2026/07/CFQ-Burns-and-Plastic.pdf",
        "a78434232a8bad14c0194ebe0f3f65c6c1839c78e6911580034760b6ce660605",
        "AIIMS/JMU/BOO/2026-27/LP/68", "Page 1 · Call for Quotation",
        "24/07/2026", "07/08/2026 03:00 PM",
        "", "", "",
        (),
        deadline_page="Page 2 · clause 6, handwritten date and printed 03:00 PM",
        scope_note="Handheld vascular Doppler. Printed purchase lines reviewed separately from the handwritten submission date.",
    ),
    ReviewedOriginal(
        "aiims-jammu", "CFQ-Surgical-Oncology.pdf",
        "https://www.aiimsjammu.edu.in/wp-content/uploads/2026/07/CFQ-Surgical-Oncology.pdf",
        "ff4259618efb2ef56c2c8523428234b1e1ad9fe1749798b665707093ea36663b",
        "AIIMS/JMU/BOO/2026-27/LP/69", "Page 1 · Call for Quotation",
        "24/07/2026", "07/08/2026 03:00 PM",
        "", "", "",
        (),
        deadline_page="Page 2 · clause 6, handwritten date and printed 03:00 PM",
        scope_note="Incentive spirometers. Printed purchase lines reviewed separately from the handwritten submission date.",
    ),
    ReviewedOriginal(
        "aiims-jammu", "CFO-Burns-and-Plastic.pdf",
        "https://www.aiimsjammu.edu.in/wp-content/uploads/2026/08/CFO-Burns-and-Plastic.pdf",
        "434f1ae3d3c3e9810c5bb929ee370cd6b072958f01c1013d81a073c78ede5f9c",
        "AIIMS/JMU/BOO/2026-27/LP/71", "Page 1 · Call for Quotation",
        "14/08/2026", "31/08/2026 03:00 PM",
        "", "", "",
        (),
        deadline_page="Page 2 · clause 6, handwritten date and printed 03:00 PM",
        scope_note="Vacuum assisted closure devices. Printed purchase lines reviewed separately from the handwritten submission date.",
    ),
    ReviewedOriginal(
        "aiims-jammu", "Final-CFQ-Biochemistry-2.pdf",
        "https://www.aiimsjammu.edu.in/wp-content/uploads/2026/04/Final-CFQ-Biochemistry-2.pdf",
        "528d37d15194d692db41f9ff78e74a86d355130ed9eb5f3055ec3e34b9dfdc29",
        "AIIMS/JMU/BOO/2025-26/LP/62", "Page 1 · Call for Quotation",
        "07/04/2026", "15/04/2026 03:00 PM",
        "", "", "",
        (),
        deadline_page="Page 2 · clause 3, handwritten date and printed 03:00 PM",
        scope_note="Biochemistry antibodies and reagents. Printed purchase lines reviewed separately from the handwritten submission date.",
    ),
    ReviewedOriginal(
        "aiims-jammu", "Final-CFQ-Biochemistry.pdf",
        "https://www.aiimsjammu.edu.in/wp-content/uploads/2026/03/Final-CFQ-Biochemistry.pdf",
        "af11630e9da7ed05e4702698925e8de2c2ac4e895873909e0703e172f967fefb",
        "AIIMS/JMU/BOO/2025-26/LP/57", "Page 1 · Call for Quotation",
        "12/03/2026", "20/03/2026 03:00 PM",
        "", "", "",
        (),
        deadline_page="Page 2 · clause 3, handwritten date and printed 03:00 PM",
        scope_note="Biochemistry antibodies and reagents. Printed purchase lines reviewed separately from the handwritten submission date.",
    ),
    ReviewedOriginal(
        "aiims-jammu", "Final-CFQ-CTVS-1.pdf",
        "https://www.aiimsjammu.edu.in/wp-content/uploads/2026/03/Final-CFQ-CTVS-1.pdf",
        "b1e6bec2b899abda11d7ef5b9d242c69d62b8aa4fc7687ba792a29bb253c1f5c",
        "AIIMS/JMU/BOO/2025-26/LP/58", "Page 1 · Call for Quotation",
        "16/03/2026", "23/03/2026 03:00 PM",
        "", "", "",
        (),
        deadline_page="Page 1 · clause 3, handwritten date and printed 03:00 PM",
        scope_note="Operating head lamp with light source. Printed purchase lines reviewed separately from the handwritten submission date.",
    ),
    ReviewedOriginal(
        "kcgmc-karnal", "d242cddbebc968ef",
        "https://kcgmc.edu.in/Tender/ShowPDF/1159",
        "2bb6ffa8dbeb62f585e04c65ac13299cb5e9f02f3e67a51e683d2ce6fc44a995",
        "HSCC/KCGMC/Medical Equipment/2015-06/07", "Page 4 · Detailed NIT, item 2",
        "24.08.2016", "22.09.2016 14:30",
        "Page 4 · Detailed NIT, item 2", "Kalpana Chawla Govt. Medical College, Karnal, Haryana", "Supply, installation, testing, commissioning and handing over for the Hospital & OPD Block at Kalpana Chawla Govt. Medical College, Karnal, Haryana.",
        (('Defibrillator with recorder and Monitor', 'DEFIBRILLATORS', 20),),
        deadline_page="Page 5 · schedule vi, receipt of tender",
        scope_note="Item 2 allocates 8 to Anaesthesia and 12 to Medicine. The monitor is integral to the defibrillator.",
    ),
    ReviewedOriginal(
        "kcgmc-karnal", "60599da71125c14b",
        "https://kcgmc.edu.in/Tender/ShowPDF/1158",
        "afa0d1ae8f996ea98ec1c15e597e94913956ec2d3584fac03267b7599eb433e2",
        "HSCC/KCGMC/Medical Equipment/2016/off/02", "Page 2 · offline NIT",
        "01.09.2016", "23.09.2016 15:00",
        "", "", "",
        (),
        deadline_page="Page 2 · schedule vi, receipt of tender",
        scope_note="Dissection tables, water baths, incubators, laboratory refrigerator and ovens. Ventilation ports are not clinical ventilators.",
    ),
    ReviewedOriginal(
        "kcgmc-karnal", "a2a2852cbb04e658",
        "https://kcgmc.edu.in/Tender/ShowPDF/3354",
        "e52b1f5522a3e7d57a754e47e24709c2c4d45433127ea33ba08f763b58fb011e",
        "HSCC/KCGMC/Medical Equipment/2015-06/13", "Page 4 · Detailed NIT",
        "11.04.2017", "02.05.2017 15:30",
        "", "", "",
        (),
        deadline_page="Page 5 · schedule vi, receipt of tender",
        scope_note="Nine ultrasound, ophthalmic, ENT and orthopaedic lines. No eligible purchase identified.",
    ),
    ReviewedOriginal(
        "icmr", "308371f6bdbf9b9c",
        "https://www.icmr.gov.in/icmrobject/custom_data/1703338788_icmr_ted_02.pdf",
        "f2a9bf9078b1e13e601fa750512d8e45d575a82946aadc291435ea72327f55ff",
        "HITES/PCD/ICMR/COVID-19/02/2020-21", "Page 3 · NIT, 2020_HLL_48438_1",
        "", "27-05-2020 01:00 PM",
        "", "", "",
        (),
        deadline_page="Page 3 · Tender Timeline, online submission",
        scope_note="160 automated RNA extraction machines. Online submission precedes the physical EMD and opening times. The document shows differing issue dates.",
    ),
    ReviewedOriginal(
        "icmr", "4d8a559ef2cd42cb",
        "https://www.icmr.gov.in/icmrobject/uploads/Tender/1760000523_quotationenquiryppno765aed.pdf",
        "bae91d8b7031099904ab1527d1d9a2f821054ffda1e535b4cfeec8a96105390a",
        "ICMR-NIV/NIOH/PP 765/2025-26", "Page 1 · quotation enquiry",
        "09.10.2025", "30.10.2025 05:30 PM",
        "", "", "",
        (),
        deadline_page="Page 1 · quotation receipt, handwritten day and month",
        scope_note="CPR/BLS training and AED wording conflicts with the washing-machine envelope label. Model and purpose need clarification.",
    ),
    ReviewedOriginal(
        "hll", "HLL/PCD/HP/12-13/",
        "https://www.lifecarehll.com/file/download/reference/ffeabd223de0d4eacb9a3e6e53e5448diYaH",
        "a935147f4d3d5de2bef0af8fecf91030c8caadbfcddb79a390fabaf40f284b3b",
        "HLL/PCD/HP/12-13/", "Page 1 · limited tender enquiry",
        "09.04.2013", "12.04.2013",
        "", "", "",
        (),
        deadline_page="Page 1 · sealed quotation",
        scope_note="Ambulance equipment rate quotation. The sealed-envelope due date gives no time.",
    ),
    ReviewedOriginal(
        "hll", "HLL/PCD/HP/04 (Pt.01)/14-15 Dated 19.08.2014",
        "https://www.lifecarehll.com/file/download/reference/566a9968b43628588e76be5a85a0f9e8hoaIeg",
        "c03e484f219b16f77e637bfef3af0dae1dd21f94cfe8d6883a9c8aa3d1149ee1",
        "HLL/PCD/HP/04 (Pt.01)/14-15", "Page 2 · limited tender enquiry",
        "19.08.2014", "05.09.2014 14:30",
        "", "", "",
        (),
        deadline_page="Page 2 · receipt of sealed quotations",
        scope_note="Annexure I on PDF page 7 lists ten laboratory products for Haroli. No target equipment identified.",
    ),
    ReviewedOriginal(
        "hll", "HLL/PSD/2025-26/TENDER/23 Dt 26.05.2025",
        "https://www.lifecarehll.com/file/download/reference/dad1b0570ebcac40e06e54e2c566d452hYOCgn4",
        "778db08d7fd17a05446e9bec3c9b0068597d276af2cbf43da90086a399bbdbb1",
        "GEM/2025/B/6275760", "Page 1 · Bid Details",
        "26-05-2025", "05-06-2025 17:00:00",
        "", "", "",
        (('Multipara Monitor High End With Accessories', 'PATIENT_MONITORS', 25),),
        item_page="Page 6 · multipara monitor, quantity column",
        scope_note="Detailed consignee is delegated to the BOQ. The HLL office in the displayed row does not establish the installation site.",
    ),
    ReviewedOriginal(
        "hll", "GEM/2025/B/6090896",
        "https://www.lifecarehll.com/file/download/reference/efe7beaa44d6e14c30432d43b2522ba2hYKLgn4",
        "79e0fb5e9df470c96e199eb24453becc379ef047b7fad73342d09e05f31e35df",
        "GEM/2025/B/6090896", "Page 1 · Bid Details",
        "26-03-2025", "05-04-2025 19:00:00",
        "", "", "",
        (('C_ARM Machine', 'C_ARM', 2),),
        item_page="Page 6 · C_ARM Machine, quantity column",
        scope_note="Detailed consignee is delegated to the BOQ. The HLL office alone does not establish the installation site.",
    ),
    ReviewedOriginal(
        "hll", "HLL/PSD/2025-26/TENDER/14 Dt 08.05.2025",
        "https://www.lifecarehll.com/file/download/reference/f9becb4fc983a43a91e182c79cc5e99chYOCfn4",
        "083a29c61d0c9a345cb7f0e9b65fd790528b072b78713057ea235d6cd1f46287",
        "GEM/2025/B/6213401", "Page 1 · Bid Details",
        "08-05-2025", "19-05-2025 19:00:00",
        "", "", "",
        (),
        scope_note="Fowler beds and electrocautery machines only.",
    ),
    ReviewedOriginal(
        "hll", "GEM/2025/B/6049854",
        "https://www.lifecarehll.com/file/download/reference/978f34620323a49beac44c046cb2117ahYKLgHw",
        "a80e8281ff86fd0de6c608ea29b16c76526bd5b4d37902f175dadc89264e47e6",
        "GEM/2025/B/6049854", "Page 1 · Bid Details",
        "12-03-2025", "22-03-2025 15:00:00",
        "", "", "",
        (),
        scope_note="Page 5 states cardiac monitor. A multiparameter specification and resolution of differing site and consignee information are needed.",
    ),
)

REMEDIATION_ORIGINALS = (
    ReviewedOriginal(
        "gem", "GEM/2026/B/8275270", "https://bidplus.gem.gov.in/showbidDocument/10167140",
        "e5e9d79847609aeb9de60e0dd5ed60f9f1d976a0369081c54d1d084d5437e027",
        "GEM/2026/B/8275270", "Page 1 · Bid Details", "10-12-2026", "31-12-2026 15:00:00",
        "Page 7 · Consignee schedule", "ESIC Model Hospital, Ramdarbar, Industrial Area Phase II, PIN 160002",
        "The consignee schedule allocates all four monitors to ESIC Model Hospital, Ramdarbar, PIN 160002.",
        (("Low End Multipara Monitor (V2)", "PATIENT_MONITORS", 4),),
        item_page="Page 1 · Item category and total quantity",
        scope_note="The original names the exact hospital and PIN. The hospital's official publication confirms its Chandigarh address.",
        delivery_days=15,
    ),
    ReviewedOriginal(
        "gem", "GEM/2026/B/8332115", "https://bidplus.gem.gov.in/showbidDocument/10233406",
        "247482bfdf48c6770e78456deb8d553938f6b97ef445a03d5aaccded4deb0d58",
        "GEM/2026/B/8332115", "Page 1 · Bid Details", "30-11-2026", "10-12-2026 16:00:00",
        "Page 5 · Consignee schedule", "Taluk General Hospital, Channarayapatna, Hassan District, PIN 573116",
        "The consignee schedule allocates one unit to Taluk General Hospital, PIN 573116.",
        (("C Arm Fluoroscope X - Ray Machine (V2)", "C_ARM", 1),),
        item_page="Page 1 · Item category and total quantity",
        scope_note="Hassan district's official PIN directory confirms delivery outside the target regions. The original closing date does not resolve the reported extension.",
        delivery_days=15,
    ),
)


REVIEWED_ORIGINALS = {
    record.digest: record for record in (
        ICMR_VENTILATORS, HITES_JHAJJAR_2026, *HISTORICAL_ORIGINALS, *REMEDIATION_ORIGINALS,
        *(ReviewedOriginal(**fields) for fields in PGIMER),
    )
}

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
