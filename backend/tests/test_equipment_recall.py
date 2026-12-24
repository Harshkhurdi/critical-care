"""Offline checks for listing leads, separate from verified purchase evidence."""

import pytest

from critical_app.adapters import ADAPTERS
from critical_app.adapters.institutional_candidates import equipment_signals, is_medical_package
from critical_app.adapters.jkmscl import SOURCE_KEY, parse_jkmscl
from critical_app.adapters.listings import matches_for
from critical_app.document_extract import equipment_category
from tests.test_jkmscl_adapter import listing_html


@pytest.mark.parametrize("title", [
    "Supply of NICU instruments",
    "Procurement of equipment for the PICU",
    "SITC of CCU systems",
    "ICU machines",
    "Purchase of instruments for O.T.",
    "Tender for operation theatre apparatus",
    "Operating theater equipment",
    "Equipment for a new Trauma Centre",
    "Rate contract for Cath Lab units",
    "Supply of equipment for Department of Anaesthesia",
    "Anesthesia machines",
    "Supply and installation of bio-medical equipments",
    "Electro Medical Devices",
    "Life-saving apparatus.",
    "Quotation for installation of equipment for NICU/PICU",
])
def test_clinical_packages_only_request_original_review(title):
    assert is_medical_package(title)
    assert equipment_signals(title, True) == {"categories": [], "potential_medical": True}
    assert equipment_signals(title, False) == {"categories": []}


@pytest.mark.parametrize("category, title", [
    ("VENTILATORS", "HFNC"),
    ("VENTILATORS", "High-Flow Nasal Cannula System"),
    ("VENTILATORS", "Neonatal Transport Ventilators"),
    ("VENTILATORS", "Portable Ventilator"),
    ("VENTILATORS", "BiPAP/CPAP machines"),
    ("VENTILATORS", "Bubble CPAP"),
    ("DEFIBRILLATORS", "Biphasic defibrillator with standard accessories"),
    ("DEFIBRILLATORS", "AED with pads"),
    ("C_ARM", "Mobile C–arm unit"),
    ("C_ARM", "X-ray Image Intensifier"),
    ("C_ARM", "Digital Fluoroscopy System"),
    ("PATIENT_MONITORS", "Multi-Parameter bedside monitors"),
    ("PATIENT_MONITORS", "Multipara monitors"),
    ("PATIENT_MONITORS", "Modular patient monitor"),
    ("PATIENT_MONITORS", "Cardiac telemetry monitoring system"),
    ("PATIENT_MONITORS", "Central Monitoring System for the Neonatal ICU"),
    ("PATIENT_MONITORS", "16 bed central patient monitoring station at GMC"),
    ("INFUSION_PUMPS", "Volumetric pumps"),
    ("INFUSION_PUMPS", "Syringe Infusion Pumps"),
    ("INFUSION_PUMPS", "PCA pump"),
    ("INFUSION_PUMPS", "Patient-controlled analgesia pump"),
    ("INFUSION_PUMPS", "Volumetric infusion workstation"),
])
def test_shared_listing_aliases_match_inside_procurement_titles(category, title):
    title = f"Supply and installation of {title}"
    assert matches_for(title) == [category]
    assert equipment_signals(title, True) == {"categories": [category]}
    assert equipment_signals(title, False) == {"categories": []}
    assert equipment_signals(f"Corrigendum to {title}", True) == {"categories": []}


@pytest.mark.parametrize("title", [
    "AMC of central monitoring stations",
    "Annual maintenance contract for NICU equipment",
    "Tender for servicing of portable ventilators",
    "Quotation for repairing of CPAP machines",
    "Replacement of the central monitoring system display",
    "Spare parts for neonatal ventilator",
    "Supply of accessories for central monitoring stations",
    "Supply of multipara monitor cables",
    "Disposable HFNC circuits",
    "Purchase of CPAP masks",
    "AED pads",
    "Battery for biphasic defibrillator",
    "Syringe pump extension sets",
    "Supply of consumables for PICU machines",
    "C-arm compatible OT table",
    "Image intensifier tubes for night vision goggles",
    "Optical image intensifier for binoculars",
    "Tender for IT/OT systems",
    "Supply of software for hospital equipment management",
    "Construction of critical care units",
    "Tender for industrial CCU equipment",
    "Supply of medical waste equipment",
    "Air ventilators for warehouse",
    "Supply of devices costing AED 25000",
    "Supply of CCTV central monitoring system for ICU",
    "Central monitoring system for fire alarms",
    "Central monitoring station for air pollution",
    "Telemetry monitors for water treatment",
    "Multiparameter water quality monitor",
    "Modular computer monitor",
    "Supply of PCA software",
    "Volumetric pump for chemical dosing",
    "Industrial syringe pump",
    "Supply of submersible pumps",
])
def test_services_accessories_and_unrelated_contexts_do_not_trigger_review(title):
    assert matches_for(title) == []
    assert equipment_signals(title, True) == {"categories": []}


def test_device_groups_are_unique_and_keep_existing_order():
    title = "Multipara monitors with central monitoring station, syringe pumps and CPAP units"
    assert matches_for(title) == ["VENTILATORS", "PATIENT_MONITORS", "INFUSION_PUMPS"]


@pytest.mark.parametrize("title", [
    "Central Monitoring System", "HFNC", "CPAP", "PCA pump", "Image Intensifier", "Telemetry Monitor",
])
def test_alias_alone_cannot_confirm_a_purchased_item(title):
    assert matches_for(title)
    assert equipment_category(title) is None


def test_original_notice_is_required_and_package_does_not_claim_verification():
    page, = ADAPTERS[SOURCE_KEY].plan()
    title = "Supply of NICU and PICU equipment"
    html = listing_html(f"""
        <tr><td></td><td>JKMSCL/ME/2026/1</td><td>TENDER</td><td>{title}</td>
            <td>30.05.2026</td><td><a href="pdf/equipment.pdf">Click to View</a></td></tr>
    """)
    notice, = parse_jkmscl(html, page)
    assert notice["potential_medical"] and not notice["categories"]
    assert notice["url"] == "https://www.jkmsclbusiness.com/pdf/equipment.pdf"
    assert notice["listed_closing"] is None
    assert not {"verified_reference", "delivery_address", "classification"} & notice.keys()
    for invalid in (html.replace("pdf/equipment.pdf", "https://untrusted.example/tender.pdf"),
                    html.replace(title, f"Amendment for {title}")):
        rejected, = parse_jkmscl(invalid, page)
        assert not rejected["categories"] and "potential_medical" not in rejected
