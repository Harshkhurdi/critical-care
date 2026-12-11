import pytest

from critical_app.adapters import hmscl_rate_contracts as hmscl
from critical_app.adapters.nic_organisations import NOTICE_HEADERS, parse_organisation_notices
from critical_app.adapters.punjab_haryana_buyers import (
    HARYANA_BOARD, HARYANA_GOVERNMENT, PUNJAB_DMER, PUNJAB_HEALTH, scoped_health_buyer_notice,
)
from critical_app.adapters.types import FetchError, PageSpec
from critical_app.delivery_geography import classify_delivery


def catalogue(page, contract_rows, total, next_link=None):
    first = (page - 1) * hmscl.PAGE_SIZE + 1
    last = first + len(contract_rows) - 1
    last_page = (total + hmscl.PAGE_SIZE - 1) // hmscl.PAGE_SIZE
    headers = "".join(f"<th>{header}</th>" for header in hmscl.HEADERS)
    rows = "".join(
        "<tr>" + "".join(f"<td>{cell}</td>" for cell in row) + "</tr>"
        for row in contract_rows
    )
    pagination = f'<a href="{next_link}">Next →</a>' if next_link else ""
    return (
        f'<p class="catalogue-count"><strong>{total}</strong> active contract(s) found.</p>'
        f'<table class="catalogue-table"><tr>{headers}</tr>{rows}</table>'
        f'<nav class="catalogue-pager">Showing {first}–{last} of {total} '
        f'<span>Page {page} of {last_page}</span>{pagination}</nav>'
    )


def contract_row(index, title="Neonatal ventilator"):
    return (index, title, f"HMSCL-RC-{index}", "1000", "Vendor", "24 Jul 2026", "26 May 2027")


def test_hmscl_rate_contract_fetch_follows_public_pages_without_creating_tender_candidates(monkeypatch):
    first = hmscl.contract_page(1)
    second = hmscl.contract_page(2)
    html_pages = {
        first.url: catalogue(1, [contract_row(index) for index in range(1, 26)], 26, second.url),
        second.url: catalogue(2, [contract_row(26, "Bi-Phasic Defibrillator")], 26),
    }
    policies = []
    monkeypatch.setattr(hmscl, "check_robots", lambda url, robots_url: policies.append((url, robots_url)))
    monkeypatch.setattr(hmscl, "public_get", lambda url, **_: html_pages[url].encode())

    adapter = hmscl.HMSCL_RATE_CONTRACTS_ADAPTER
    assert adapter.plan() == [first]
    initial = adapter.fetch(first)
    assert initial.reported_results == 26
    assert initial.followups == (second,)
    assert initial.data[0]["equipment_categories"] == ["VENTILATORS"]
    final = adapter.fetch(initial.followups[0])
    assert final.reported_results == 26
    assert final.followups == ()
    assert policies == [(page.url, f"{hmscl.ORIGIN}/robots.txt") for page in (first, second)]
    observation, = final.data
    assert observation["equipment_categories"] == ["DEFIBRILLATORS"]
    assert observation["reference"] == "HMSCL-RC-26"
    assert observation["contract_valid_till"] == "2027-05-26"
    assert observation["kind"] == "rate_contract"
    assert observation["categories"] == []
    assert not observation.get("potential_medical")
    assert "listed_end_date" not in observation


def test_hmscl_fails_on_incomplete_pages_or_unexpected_pager():
    page = hmscl.contract_page(1)
    rows = [contract_row(index) for index in range(1, 26)]
    next_url = hmscl.contract_page(2).url
    html = catalogue(1, rows, 26, next_url)
    for broken in (
        html.replace(next_url, "https://unrelated.example"),
        html.replace("Page 1 of 2", "Page 1 of 20"),
        html.replace("Showing 1–25", "Showing 1–24"),
        html.replace("24 Jul 2026", "03 Jan 2028"),
    ):
        with pytest.raises(ValueError):
            hmscl.parse_rate_contracts(broken, page)


def test_hmscl_keeps_challenges_and_unsupported_pages_out_of_listing_results(monkeypatch):
    adapter = hmscl.HMSCL_RATE_CONTRACTS_ADAPTER
    monkeypatch.setattr(hmscl, "check_robots", lambda *_: None)
    monkeypatch.setattr(hmscl, "public_get", lambda *_args, **_kwargs: b'<input name="captcha">')
    with pytest.raises(FetchError, match="requested a CAPTCHA") as blocked:
        adapter.fetch(hmscl.contract_page(1))
    assert blocked.value.error_code == "CAPTCHA_REQUIRED"
    with pytest.raises(FetchError) as bad_link:
        adapter.fetch(PageSpec("equipment-rate-contracts:2", 2, "https://unrelated.example"))
    assert bad_link.value.error_code == "UNSUPPORTED_PAGE"


def test_phsc_shared_procurement_reference_keeps_separate_nic_tender_identities():
    parent = "Department of Health and Family Welfare"
    chain = parent + "||Punjab Health System Corporation||Medical Wing"
    notice_rows = [
        ("2026_DHFW_162060_1", "Procurement of ICU Ventilator"),
        ("2026_DHFW_162062_1", "Procurement of Multi Para Monitor"),
    ]
    headers = "".join(f"<th>{header}</th>" for header in NOTICE_HEADERS)
    rows = "".join(
        f"<tr><td>{number}</td><td>25-Feb-2026 02:15 PM</td><td>24-Aug-2026 04:00 PM</td>"
        f'<td>25-Aug-2026 04:00 PM</td><td><a href="?tender">[{title}]</a> '
        f"[PHSC/Proc./CCB/2025-26/80][{tender_id}]</td><td>{chain}</td></tr>"
        for number, (tender_id, title) in enumerate(notice_rows, 1)
    )
    page = PageSpec("organisation:phsc", 200, "https://eproc.punjab.gov.in/nicgep/app")
    first, second = parse_organisation_notices(
        f'<table id="table"><tr>{headers}</tr>{rows}</table>', page, "punjab-eproc", parent, 2,
    )
    assert first["listed_reference"] == second["listed_reference"]
    assert (first["reference"], second["reference"]) == (notice_rows[0][0], notice_rows[1][0])
    assert first["key"] != second["key"]


@pytest.mark.parametrize(
    "source,parent,branch,title,reference,scopes,potential",
    [
        ("punjab-eproc", PUNJAB_DMER, "Punjab Institute of Liver and Biliary Sciences",
         "Procurement of equipment", "PILBS/2025/005", ["pilbs-mohali"], True),
        ("punjab-eproc", PUNJAB_DMER, "Punjab Institute of Liver and Biliary Sciences",
         "House Keeping and Hospital Infection Control", "PILBS/2025/TENDER/0033", ["pilbs-mohali"], False),
        ("punjab-eproc", PUNJAB_HEALTH, "Punjab Health System Corporation||Medical Wing",
         "Supply of Equipment, Instruments for BLS Ambulances", "PHSC/Proc/ERS108/2024/168",
         ["phsc", "phsc-ers108"], False),
        ("punjab-eproc", PUNJAB_HEALTH, "Punjab Health System Corporation||Medical Wing",
         "Equipment for District Hospital Hoshiarpur", "PHSC/Proc/2026/123", ["phsc", "punjab-district-hospitals"], False),
        ("punjab-eproc", PUNJAB_DMER, "Baba Farid University of Health Sciences",
         "ABG Machine on Rental Regent Basis for GGSMCH Faridkot", "BFUHS/PPL/83/2026", ["bfuhs", "ggsmch"], False),
        ("haryana-etenders", HARYANA_GOVERNMENT, "Maharaja Agrasen Medical College",
         "Procurement of Equipment Anesthesia five", "Tender/2026/Equipments Anesthesia-5", ["mamc-agroha"], True),
        ("haryana-etenders", HARYANA_GOVERNMENT, "Maharaja Agrasen Medical College",
         "Procurement of Equipment Anesthesia maintenance", "other", ["mamc-agroha"], False),
        ("haryana-etenders", HARYANA_BOARD, "Haryana Medical Services Corpn Ltd",
         "Equipment for Civil Hospital Ambala Cantt", "example", ["hmscl", "haryana-district-hospitals"], False),
    ],
)
def test_nic_scope_labels_are_based_on_exact_issuer_and_explicit_title_or_reference(
    source, parent, branch, title, reference, scopes, potential,
):
    notice = {"listed_organisation": f"{parent}||{branch}", "listed_reference": reference, "categories": []}
    scoped = scoped_health_buyer_notice(source, parent, notice, title)
    assert scoped["listed_buyer_scopes"] == scopes
    assert "listed_buyer_scopes" not in notice
    assert scoped["categories"] == []
    assert bool(scoped.get("potential_medical")) is potential
    assert "delivery_address" not in scoped


def test_nic_scope_withholds_unvalidated_or_unrelated_children_and_preserves_other_portals():
    notice = {
        "listed_organisation": "Haryana Government||Engineer-in-Chief||Maharaja Agrasen Medical College",
        "categories": ["VENTILATORS"],
    }
    assert scoped_health_buyer_notice("haryana-etenders", HARYANA_GOVERNMENT, notice, "Ventilator") is None
    notice["listed_organisation"] = "Haryana Government||Maharaja Agrasen Medical College Supplies"
    assert scoped_health_buyer_notice("haryana-etenders", HARYANA_GOVERNMENT, notice, "Ventilator") is None
    assert scoped_health_buyer_notice("uttarakhand-etenders", "Other", notice, "Ventilator") is notice


@pytest.mark.parametrize(
    "address,region,district,institution",
    [
        ("PILBS, Phase 3B1, S.A.S Nagar", "punjab", "Sahibzada Ajit Singh Nagar",
         "Punjab Institute of Liver and Biliary Sciences, Mohali"),
        ("BBMB Hospital, Nangal", "punjab", "Rupnagar", "BBMB Hospital Nangal"),
        ("Divisional Hospital/FZR", "punjab", "Firozpur", "Northern Railway Divisional Hospital Firozpur"),
        ("Military Hospital, Jalandhar Cantonment", "punjab", "Jalandhar", "Military Hospital Jalandhar"),
        ("District Hospital Faridkot", "punjab", "Faridkot", "Civil Hospital Faridkot"),
        ("Civil Hospital Hoshiarpur, Jalandhar Road", "punjab", "Hoshiarpur", "Civil Hospital Hoshiarpur"),
        ("MAMC, Agroha - 125047", "haryana", "Hisar", "Maharaja Agrasen Medical College, Agroha"),
        ("Civil Hospital Ambala Cantt", "haryana", "Ambala", "Civil Hospital Ambala Cantt"),
    ],
)
def test_campus_identity_only_comes_from_the_delivery_address(address, region, district, institution):
    result = classify_delivery(address)
    assert (result.status, result.region_key, result.district, result.institution) == (
        "verified", region, district, institution,
    )
    assert result.reference_url.startswith("https://")
    assert classify_delivery("", office=address).status == "unknown"


@pytest.mark.parametrize("address", [
    "PILBS", "MAMC", "174 Military Hospital", "Army office, Jalandhar",
    "Civil Hospital, Jalandhar", "Divisional Railway Hospital, Delhi", "BBMB Electrical Stores, Nangal Township",
    "Civil Hospital Ambala, Haryana", "Guru Gobind Singh Medical College and Hospital, Faridkot",
])
def test_buyer_or_unrelated_hospital_names_do_not_match_scoped_campuses(address):
    assert classify_delivery(address).institution is None
