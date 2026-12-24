"""Named healthcare buyers within the public Punjab and Haryana NIC organisation lists."""

import re

from .institutional_candidates import NON_ACQUISITION, SUPPLEMENTAL


PUNJAB_DMER = "Department of Medical Education and Research"
PUNJAB_HEALTH = "Department of Health and Family Welfare"
HARYANA_GOVERNMENT = "Haryana Government"
HARYANA_BOARD = "Haryana Board Corporation"

REGIONAL_ORGANISATIONS = {
    "punjab-eproc": (
        ("medical-education", PUNJAB_DMER),
        ("health-and-family-welfare", PUNJAB_HEALTH),
    ),
    "haryana-etenders": (
        ("government-health-buyers", HARYANA_GOVERNMENT),
        ("board-health-buyers", HARYANA_BOARD),
    ),
}

PUNJAB_MEDICAL_BUYERS = {
    ("Punjab Institute of Liver and Biliary Sciences",): "pilbs-mohali",
    ("Dr B R Ambedkar Inst. of Medical Sciences - Mohali",): "aims-mohali",
    ("Baba Farid University of Health Sciences",): "bfuhs",
    ("Directorate of Research and Medical Education", "Medical Suptt. Rajindra Hospital - Patiala"): "rajindra-hospital",
    ("Directorate of Research and Medical Education", "Principal Govt. Medical College - Amritsar"): "gmc-amritsar",
}
PUNJAB_HEALTH_BUYERS = {
    ("Punjab Health System Corporation", "Medical Wing"): "phsc",
    ("State Health Agency",): "punjab-health",
}
HARYANA_GOVERNMENT_BUYERS = {
    ("Maharaja Agrasen Medical College",): "mamc-agroha",
    ("PGIMS Rohtak",): "pgims-rohtak",
    ("BPS Govt Medical College Women Sonepat",): "bps-gmc",
    ("Kalpana Chawla Govt Medical College Karnal",): "kcgmc-karnal",
    ("Health", "Civil Surgeon Hisar"): "haryana-district-hospitals",
    ("Health", "Civil Surgeon Faridabad"): "haryana-district-hospitals",
    ("Health", "Civil Surgeon Gurgaon"): "haryana-district-hospitals",
    ("Health", "Civil Surgeon Panipat"): "haryana-district-hospitals",
}
HARYANA_BOARD_BUYERS = {
    ("Haryana Medical Services Corpn Ltd",): "hmscl",
}
EXACT_BUYER_BRANCHES = {
    ("punjab-eproc", PUNJAB_DMER): PUNJAB_MEDICAL_BUYERS,
    ("punjab-eproc", PUNJAB_HEALTH): PUNJAB_HEALTH_BUYERS,
    ("haryana-etenders", HARYANA_GOVERNMENT): HARYANA_GOVERNMENT_BUYERS,
    ("haryana-etenders", HARYANA_BOARD): HARYANA_BOARD_BUYERS,
}

ERS108_REFERENCE = re.compile(r"PHSC/Proc/ERS108/[0-9]{4}/[0-9]+", re.I)
PUNJAB_DISTRICT_HOSPITAL = re.compile(r"\b(?:civil|district) hospital[ ,.-]+(?:faridkot|hoshiarpur)\b", re.I)
GGSMCH_NAME = re.compile(r"\b(?:ggsmch|guru gobind singh medical college (?:and|&) hospital)\b", re.I)
AMBALA_CANTT_HOSPITAL = re.compile(r"\bcivil hospital[ ,.-]+ambala[ ,.-]+(?:cantt|cantonment)\b", re.I)

# A generic title on these reviewed healthcare branches can identify an attachment
# review candidate. The title alone cannot confirm a device or delivery address.
GENERIC_PACKAGE_TITLES = {
    "pilbs-mohali": re.compile(r"(?:procurement of equipments?|tender\s*:\s*hospital instruments?)", re.I),
    "aims-mohali": re.compile(r"purchase of machinery and equipments?", re.I),
    "mamc-agroha": re.compile(r"procurement of equipments? (?:anaesthesia|anesthesia)(?: [\w-]+)?", re.I),
}


def scoped_health_buyer_notice(source: str, organisation: str, notice: dict, title: str) -> dict | None:
    """Keep only known child buyers after the public parent result has been validated."""
    branches = EXACT_BUYER_BRANCHES.get((source, organisation))
    if branches is None:
        return notice

    chain = tuple(part.strip() for part in notice["listed_organisation"].split("||"))
    if chain[0] != organisation or (buyer := branches.get(chain[1:])) is None:
        return None

    scopes = [buyer]
    if buyer == "phsc":
        if ERS108_REFERENCE.fullmatch(notice.get("listed_reference") or ""):
            scopes.append("phsc-ers108")
        if PUNJAB_DISTRICT_HOSPITAL.search(title):
            scopes.append("punjab-district-hospitals")
    elif buyer == "bfuhs" and GGSMCH_NAME.search(title):
        scopes.append("ggsmch")
    elif buyer == "haryana-district-hospitals" and chain[1] == "Health":
        # Only reviewed Civil Surgeon chains under Health, never a board purchase
        # on behalf of a district hospital.
        scopes.append("haryana-health")
    elif buyer == "hmscl" and AMBALA_CANTT_HOSPITAL.search(title):
        scopes.append("haryana-district-hospitals")

    result = {**notice, "listed_buyer_scopes": scopes}
    package = GENERIC_PACKAGE_TITLES.get(buyer)
    if (package and package.fullmatch(title) and not result["categories"]
            and not (NON_ACQUISITION.search(title) or SUPPLEMENTAL.search(title))):
        result["potential_medical"] = True
    return result
