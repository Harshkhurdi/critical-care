"""Recognize possible medical equipment packages for document review."""

import re

from .listings import NON_ACQUISITION as NON_ACQUISITION, is_non_acquisition, matches_for, normalized_title


SUPPLEMENTAL = re.compile(
    r"\b(?:corrigend(?:um|a)|addend(?:um|a)|amendments?|cancellation|withdrawal|extension)\b", re.I,
)
CLINICAL_AREA = (
    r"(?:medical(?: colleges?)?|hospitals?|[np]?icus?|ccus?|intensive care(?: units?)?|critical care|"
    r"emergency(?: departments?)?|radiology|OTs?|operati(?:on|ng) theat(?:re|er)s?|trauma cent(?:re|er)s?|"
    r"cath ?labs?|ana?esthesia|bio ?medical|electro ?medical|life ?saving)"
)
EQUIPMENT = r"(?:equipments?|devices?|machinery|instruments?|systems?|machines?|apparatus|units?)"
CLINICAL_EQUIPMENT = re.compile(
    rf"\b{CLINICAL_AREA} (?:medical |surgical )?{EQUIPMENT}\b"
    rf"|\b{EQUIPMENT} (?:for|of|in) (?:a |the )?(?:new |government )?(?:department of )?{CLINICAL_AREA}\b",
    re.I,
)
ACQUISITION = re.compile(
    r"\b(?:procurement|purchas(?:e|ing)|supply|installation|SITC|tenders?|quotations?|packages?|rate contract|BOQ)\b",
    re.I,
)
NON_CLINICAL = re.compile(
    r"\b(?:IT|CCTV|surveillance|security|cyber ?security|operational technology|industrial|networking|"
    r"software|management systems?|fire alarms?|power supply|air conditioning|electrical|"
    r"waste|laundry|furniture|civil works|construction|renovation|staffing|recruitment|outsourcing)\b",
    re.I,
)


def is_medical_package(title: str) -> bool:
    title = normalized_title(title).strip(" .")
    match = CLINICAL_EQUIPMENT.search(title)
    return bool(
        match and (ACQUISITION.search(title) or match.group() == title)
        and not SUPPLEMENTAL.search(title) and not is_non_acquisition(title) and not NON_CLINICAL.search(title)
    )


def equipment_signals(title: str, has_notice: bool) -> dict:
    if not has_notice or SUPPLEMENTAL.search(title):
        return {"categories": []}
    categories = matches_for(title)
    if categories or not is_medical_package(title):
        return {"categories": categories}
    return {"categories": [], "potential_medical": True}
