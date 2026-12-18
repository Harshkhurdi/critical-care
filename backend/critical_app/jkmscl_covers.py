"""Evidence on the reviewed JKMSCL critical-care and equipment bid covers."""

from datetime import datetime
from hashlib import sha256
import re

import pymupdf


ISSUER = "JAMMU AND KASHMIR MEDICAL SUPPLIES CORPORATION LTD."
MACHINERY_690 = "NIT/JKMSCL/M&E/2026/690"
MACHINERY_690_ORIGINAL = "https://www.jkmsclbusiness.com/pdf/sbd690.compressed.pdf"
MACHINERY_690_EXTENSION = "https://www.jkmsclbusiness.com/pdf/8283-86.pdf"
MACHINERY_690_EXTENSION_DIGEST = "27268a03339b5a85563c3070cd3f78b14e3abde6ebeac023f0748c42f4a1f74b"
MACHINERY_EXTRACTION_REVIEWS = {
    "NIT/JKMSCL/M&E/2025/664": "6e9db95cc9073ae1304f134c4903143f4ed9dee2d6be522c9ca155998e04b5a0",
    "NIT/JKMSCL/M&E/2026/715": "d312252a1e1ebd9f4b3b9671fc9173ed0e26bc190a8d5eb56269e51f916562e2",
    "NIT/JKMSCL/M&E/2026/684": "09c8990c6322c1406fa09e8a4cb8d804051b4c661dd2091142b56006def81ab7",
}
CRITICAL = r"JKMSCL/Criticalcare/20[0-9]{2}-[0-9]{2}/New/[0-9]{2}"
MACHINERY = r"NIT/JKMSCL/M&E/20[0-9]{2}/\s*[0-9]{1,5}"
PURCHASES = (
    (r"Adult and Pediatric Ventilator", "VENTILATORS"),
    (r"Multichannel Monitor", "PATIENT_MONITORS"),
    (r"HL-7 Compatible Infusion Pumps", "INFUSION_PUMPS"),
)
REVIEWED_WAREHOUSE_SCHEDULES = {
    "JKMSCL/Criticalcare/2025-26/New/02": (
        "6085025f1c41e03a5021c9b372af7b8dabb39f4602e0018ad0ea21d7fbd98177", 200, 89, 92,
    ),
    "JKMSCL/Criticalcare/2025-26/New/03": (
        "e9c9df2ff94956d69c45d19d8ba5d327c6301897f53cf51de3ac6a145a9c9e41", 300, 89, 92,
    ),
    "JKMSCL/Criticalcare/2025-26/New/06": (
        "e92cd778f7625582025f2edb9d9088c8c3574a99d4ff5af0c0efcccbabc7b90e", 100, 91, 94,
    ),
}


def reviewed_machinery_extension(tender, step, kind, digest):
    return (
        kind == "pdf" and digest == MACHINERY_690_EXTENSION_DIGEST
        and tender["source_key"] == "jkmscl" and tender["official_id"] == MACHINERY_690
        and tender["verified_reference"] in {None, MACHINERY_690}
        and tender["url"] == MACHINERY_690_ORIGINAL
        and step["kind"] == "related" and step["url"] == MACHINERY_690_EXTENSION
    )


def warehouse_delivery(blob, reference, items):
    """Read the exact official quantity and warehouse clauses beyond the normal text budget."""
    expected = REVIEWED_WAREHOUSE_SCHEDULES.get(reference)
    if not expected or len(items) != 1:
        return None
    digest, quantity, destination_page, delivery_page = expected
    if items[0]["quantity"] != quantity or sha256(blob).hexdigest() != digest:
        return None
    with pymupdf.open(stream=blob, filetype="pdf") as pdf:
        schedule, conditions, delivery = (
            " ".join(pdf[page - 1].get_text().split()) for page in (63, destination_page, delivery_page)
        )
    address = "Regional Drug Ware House Bemina Srinagar Jammu and Kashmir 190018"
    clause = "The delivery destination shall be made at Regional Drug ware House Bemina, Srinagar."
    if (f"JTFRP {quantity} Numbers Attached as Annexure I" not in schedule
            or f"Project Site(s)/Final Destination(s) is : Jammu and Kashmir Medical Supplies Corporation Limited {address}" not in conditions
            or clause not in delivery):
        return None
    return {
        "address": address, "quantity": quantity, "location": f"Page {destination_page}",
        "consignee_name": "JKMSCL Regional Drug Warehouse, Bemina",
        "item_description": items[0]["description"], "item_location": items[0]["location"],
        "item_declared_quantity": quantity,
        "excerpt": f"Final destination: {address}. Delivery confirmed on page {delivery_page}.",
    }


TABLE_HEADING = re.compile(
    r"TABLE-1 S\. No Item Code NAME OF THE EQUIPMENT Average Annual turnover for last 03 years\b", re.I,
)
TABLE_ROW = re.compile(
    r"(?P<number>\d{1,3})[.)]? (?P<code>[A-Z]{2,9}\d{2,6}) "
    r"(?P<name>[^\n]{1,230}?) \d+(?:\.\d+)? Crore\b", re.I,
)
# Match purchase-line names only. A turnover amount is never a unit count.
TABLE_EQUIPMENT = (
    (r"(?:Transport|High frequency) Ventilator", "VENTILATORS"),
    (r"(?:Compressor Based ICU Ventilator|High End ICU Ventilator Adult/Pediatric/Neonatal)", "VENTILATORS"),
    (r"Multipara Monitor with invasive blood monitoring system with transducers", "PATIENT_MONITORS"),
    (r"Invasive Patient Monitor", "PATIENT_MONITORS"),
    (r"Multipara Monitor", "PATIENT_MONITORS"),
    (r"Defibrillator", "DEFIBRILLATORS"),
    (r"(?:Mobile C-Arm \(Fluoroscopy\) Machine|High End C-Arm Machine|C-Arm 15 Kw Flat Panel Detector\.?)", "C_ARM"),
    (r"I Compatible Syringe Infusion Pump", "INFUSION_PUMPS"),
)


def machinery_items(sections):
    """Read the issuer's numbered Table 1, stopping before the eligibility prose."""
    items = []
    ordinal = 1
    for page, text in sections:
        if page not in ("Page 7", "Page 8"):
            continue
        value = " ".join(text.split())
        if page == "Page 7":
            heading = TABLE_HEADING.search(value)
            if not heading:
                return []
            value = value[heading.end():].strip()
        elif ordinal > 1:
            header = re.match(r"8 E BID FOR THE PROCUREMENT OF MACHINERY & EQUIPMENT \(20\d{2}\) ", value)
            if not header:
                return []
            value = value[header.end():]
        else:
            return []
        while match := TABLE_ROW.match(value):
            if int(match["number"]) != ordinal:
                return []
            name = match["name"]
            for pattern, category in TABLE_EQUIPMENT:
                if re.fullmatch(pattern, name, re.I):
                    items.append({
                        "description": f'{match["code"]} · {name}', "location": page,
                        "category": category, "quantity": None,
                    })
                    break
            ordinal += 1
            value = value[match.end():].strip()
        if value.startswith("The Average Annual Turn Over required for the above items"):
            return items
        if value:
            return []
    return []


def cover_evidence(first_page, *, sections=()):
    value = " ".join(first_page.split())
    if ISSUER not in value:
        return {}, []
    critical = re.findall(rf"\bBID REFERENCE\s*:\s*({CRITICAL})(?![0-9])", value, re.I)
    machinery = re.findall(rf"\bREFERENCE NO\s*:\s*({MACHINERY})\s+DATED\s*:", value, re.I)
    if len(critical) + len(machinery) != 1:
        return {}, []
    fields = {"bid_reference": re.sub(r"\s+", "", (critical or machinery)[0]), "buyer": ISSUER}
    items = []
    if critical:
        closings = re.findall(r"LAST DATE AND TIME FOR SUBMISSION OF BIDS\s*:\s*(\d{2}\.\d{2}\.\d{4})"
                              r"\s+upto\s+(\d{1,2})\.(\d{2})\s+([AP])\.?M\.?", value, re.I)
        if len(closings) == 1:
            day, hour, minute, half_day = closings[0]
            stamp = clock(f"{day} {hour}:{minute} {half_day.upper()}M", "%d.%m.%Y %I:%M %p")
            if stamp:
                fields["submission_deadline"] = stamp
        for label, category in PURCHASES:
            lines = re.findall(rf"Supply and Installation of ({label})\s*\(([1-9][0-9]{{0,6}})\s+(?:Nos|Numbers)\)", value, re.I)
            if len(lines) == 1:
                description, total = lines[0]
                items.append({"description": description, "category": category, "location": "Page 1", "quantity": int(total), "unit": "Number"})
    else:
        closings = re.findall(r"LAST DATE OF SUBMISSION OF ONLINE BIDS\s*:\s*(\d{2}-\d{2}-\d{4})\s+upto\s+(\d{4})\s+hrs", value, re.I)
        if len(closings) == 1:
            stamp = clock(" ".join(closings[0]), "%d-%m-%Y %H%M")
            if stamp:
                fields["submission_deadline"] = stamp
        heading = re.search(r"E-BID FOR THE PROCUREMENT OF .{0,130}\bDEFIBRILLATOR AND INVASIVE PATIENT MONITOR\b", value, re.I)
        items = machinery_items(sections)
        if heading and not items:
            items.extend({"description": name, "category": category, "location": "Page 1", "quantity": None}
                         for name, category in (("Defibrillator", "DEFIBRILLATORS"), ("Invasive patient monitor", "PATIENT_MONITORS")))
    return {k: {"value": v, "location": "Page 1"} for k, v in fields.items()}, items


def clock(value, format_string):
    try:
        return datetime.strptime(value, format_string).strftime("%d-%m-%Y %H:%M:%S")
    except ValueError:
        return None
