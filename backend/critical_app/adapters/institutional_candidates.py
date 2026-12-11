"""Recognize possible medical equipment packages for document review."""

import re

from .listings import matches_for


SUPPLEMENTAL = re.compile(r"\b(?:corrigendum|addendum|cancellation|withdrawal|extension)\b", re.I)
NON_ACQUISITION = re.compile(r"\b(?:maintenance|repairs?|disposal|condemned|calibration|rental|hiring|refurbishment)\b", re.I)
CLINICAL_EQUIPMENT = re.compile(
    r"\b(?:medical|hospital|icu|intensive care|critical care|emergency(?: department)?|radiology) "
    r"(?:equipment|devices|machinery)\b"
    r"|\b(?:equipment|machinery) for (?:a |the )?(?:new |government )?"
    r"(?:medical colleges?|hospitals?|icus?|intensive care|emergency departments?)\b",
    re.I,
)
ACQUISITION = re.compile(
    r"\b(?:procurement|purchas(?:e|ing)|supply|installation|tender|quotations?|packages?|rate contract)\b",
    re.I,
)
CENTRAL_MONITOR = re.compile(r"central (?:patient )?monitoring (?:systems?|stations?)\.?", re.I)


def is_medical_package(title: str) -> bool:
    match = CLINICAL_EQUIPMENT.search(title)
    return bool(match and not SUPPLEMENTAL.search(title) and not NON_ACQUISITION.search(title) and (
        ACQUISITION.search(title) or match.group().casefold() == title.casefold()
    ))


def equipment_signals(title: str, has_notice: bool) -> dict:
    if not has_notice or SUPPLEMENTAL.search(title):
        return {"categories": []}
    categories = matches_for(title)
    if "PATIENT_MONITORS" not in categories and CENTRAL_MONITOR.fullmatch(title):
        categories.append("PATIENT_MONITORS")
    if categories or not is_medical_package(title):
        return {"categories": categories}
    return {"categories": [], "potential_medical": True}
