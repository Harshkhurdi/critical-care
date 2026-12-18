"""Regional source additions observed on the public lists in December 2026."""

from datetime import date
import json

import pytest

from critical_app.adapters import ADAPTERS, gem, jkmscl, nic_public_home, skims
from critical_app.adapters.jk_chd_buyers import REGIONAL_BUYERS
from critical_app.adapters.listings import stable_hash
from critical_app.adapters.types import FetchError, PageSpec
from critical_app.auto_verify_sources import document_route
from critical_app.delivery_geography import classify_delivery
from critical_app.jkmscl_covers import ISSUER, cover_evidence
from critical_app.reviewed_originals import matching_reviewed_original
from critical_app.reviewed_pgimer import BINDINGS

from .test_jkmscl_adapter import listing_html


def test_new_gem_buyers_are_independent_of_delivery_and_existing_numbering():
    adapter = ADAPTERS["gem"]
    planned = adapter.plan_comprehensive(date(2026, 12, 11))
    assert len({page.number for page in planned}) == len(planned)
    assert gem.REGIONAL_BY_KEY["pgimer-chandigarh"][0] == 2
    for key, form, value, state in REGIONAL_BUYERS:
        page, = [p for p in planned if p.key.startswith(f"deep:regional-{key}:")]
        assert adapter.accepts_page(page)
        query, _, start, end, ordinal = adapter.regional_position(page)
        payload = gem.advanced_payload(query, start.isoformat(), end.isoformat(), ordinal)
        assert query.form == form == "buyer-state"
        assert payload["buyerState"] == state and payload["organization"] == value
        assert "city_name_con" not in payload
        assert payload["bidEndToMin"] == "2027-01-09"
    assert gem.REGIONAL_BY_KEY["chandigarh-gmsh16"][1].value == "GMSH16"
    assert gem.REGIONAL_BY_KEY["chandigarh-nrhm"][1].value.endswith(" ")
    assert gem.REGIONAL_BY_KEY["chandigarh"][1].form == "consignee"


def test_690_corrigendum_schedules_package_review_without_changing_original_deadline():
    page, = ADAPTERS["jkmscl"].plan()
    html = listing_html("""
        <tr><td></td><td rowspan="2">NIT/JKMSCL/M&amp;E/2026/690</td>
        <td>NOTICE INVITING TENDER</td><td>E-BID FOR THE PROCUREMENT OF MACHINERY &amp; EQUIPMENTS</td>
        <td>08-06-2026 upto 1600 hrs</td><td><a href="pdf/sbd690.compressed.pdf">View</a></td></tr>
        <tr><td>CORRIGENDUM</td><td>Corrigendum (690).</td><td>15.12.2026 upto 1600 hrs</td>
        <td><a href="pdf/8283-86.pdf">View</a></td></tr>
        <tr><td></td><td>NIT/JKMSCL/M&amp;E/2026/719</td>
        <td>TENDER</td><td>E-BID FOR THE PROCUREMENT OF MACHINERY &amp; EQUIPMENTS “SPECT CT”</td>
        <td>15-12-2026 upto 1600 hrs</td><td><a href="pdf/spect.pdf">View</a></td></tr>
    """)
    original, amendment, spect = jkmscl.parse_jkmscl(html, page, as_of=date(2026, 12, 11))
    assert original["categories"] == [] and original["potential_medical"] is True
    assert original["listed_closing"] == "2026-06-08T16:00:00+05:30"
    assert original["linked_notices"][0]["listed_closing"] == "2026-12-15T16:00:00+05:30"
    assert original["linked_notices"][0]["url"] == amendment["url"]
    assert not any(n.get("potential_medical") for n in (amendment, spect))
    elapsed = jkmscl.parse_jkmscl(html, page, as_of=date(2026, 12, 16))[0]
    assert elapsed["key"] == original["key"] and elapsed["listing_title"] == original["listing_title"]
    assert not elapsed.get("potential_medical")
    unknown = html.replace("08-06-2026 upto 1600 hrs", "Refer to bid")
    assert jkmscl.parse_jkmscl(unknown, page, as_of=date(2026, 12, 16))[0]["potential_medical"]
    external = html.replace("pdf/sbd690.compressed.pdf", "https://example.invalid/file.pdf")
    assert not jkmscl.parse_jkmscl(external, page, as_of=date(2026, 12, 11))[0].get("potential_medical")


def test_machinery_schedule_keeps_lots_and_ignores_turnover_and_accessories():
    first = f"{ISSUER} REFERENCE NO: NIT/JKMSCL/M&E/2026/690 DATED: 25/04/2026"
    page7 = """TABLE-1 S. No Item Code NAME OF THE EQUIPMENT Average Annual turnover for last 03 years
        1 GMCS03 Transport Ventilator 05 Crore
        2 GMCS05 Multipara Monitor with invasive blood monitoring system with transducers 05 Crore
        3 GMCS07 High frequency ventilator 05 Crore
        4 GMCS22 Defibrillator 50 Crore"""
    page8 = """8 E BID FOR THE PROCUREMENT OF MACHINERY & EQUIPMENT (2025)
        5 GMCS33 Mobile C-Arm (Fluoroscopy) Machine 05 Crore
        6 GMCS34 Defibrillator batteries 05 Crore
        The Average Annual Turn Over required for the above items"""
    sections = [("Page 7", page7), ("Page 8", page8)]
    fields, items = cover_evidence(first, sections=sections)
    assert fields["bid_reference"]["value"].endswith("/690")
    assert [item["category"] for item in items] == [
        "VENTILATORS", "PATIENT_MONITORS", "VENTILATORS", "DEFIBRILLATORS", "C_ARM",
    ]
    assert items[-1]["location"] == "Page 8" and all(item["quantity"] is None for item in items)
    assert not cover_evidence("Different publisher", sections=sections)[1]
    assert not cover_evidence(first, sections=sections[:1])[1]
    assert not cover_evidence(first, sections=[("Page 7", page7), ("Page 8", page8.replace("5 GMCS33", "9 GMCS33"))])[1]


def test_689_repeated_issuer_code_does_not_join_two_lots_or_invent_state_identifiers():
    first = f"{ISSUER} REFERENCE NO: NIT/JKMSCL/M&E/2026/ 689 DATED: 24/04/2026"
    table = """TABLE-1 S. No Item Code NAME OF THE EQUIPMENT Average Annual turnover for last 03 years
        1 GMCHN01 HIGH END FIBROSCAN WORK STATION 05 Crore 2. GMCHN02 DEFIBRILLATOR 05 Crore
        3. GMCHN01 INVASIVE PATIENT MONITOR 05 Crore The Average Annual Turn Over required for the above items"""
    _, items = cover_evidence(first, sections=[("Page 7", table)])
    assert [item["description"] for item in items] == [
        "GMCHN02 · DEFIBRILLATOR", "GMCHN01 · INVASIVE PATIENT MONITOR",
    ]
    assert all(i["quantity"] is None and "state_tender_id" not in i for i in items)


@pytest.mark.parametrize("suffix", ["Tenders/NIT_02_Imports_Retender.docx", "documents/nito6imports2011.doc",
                                    "Tenders/notice.pdf.pagespeed.ce.ZebOU2kbon.pdf"])
def test_skims_legacy_attachment_is_manual_only_and_never_a_viewer(suffix):
    url = skims.ORIGIN + "/images/" + suffix
    article = '<meta name="title" content="Tender">' + ''.join(
        f'<a class="edocs_link" href="{href}">Download</a>'
        for href in (url, url, "https://other.invalid/images/Tenders/x.pdf", "/images/Tenders/a%2Fb.pdf")
    )
    notice = {"listing_title": "Tender"}
    skims.enrich_documents(notice, article)
    assert notice["linked_notices"] == []
    assert notice["manual_attachments"] == [{"url": url, "format": suffix.split(".")[-1]}]
    assert document_route(url) is None


@pytest.mark.parametrize("binding,quantity", tuple(zip(BINDINGS, (2, 3))))
def test_pgimer_item_level_delivery_and_exact_identity(binding, quantity):
    tender = {"source_key": "gem", "official_id": binding["reference"], "url": binding["url"],
              "verified_reference": binding["reference"]}
    step = {"kind": "document", "url": binding["url"]}
    record = matching_reviewed_original(tender, step, binding["digest"])
    assert record and record.lines[0][1:] == ("DEFIBRILLATORS", quantity)
    assert record.delivery_page.startswith("Page 5") and record.item_page.startswith("Page 5")
    assert classify_delivery(record.destination).state == "Chandigarh"
    assert matching_reviewed_original(tender, step, "0" * 64) is None
    assert matching_reviewed_original(tender, {**step, "kind": "related"}, record.digest) is None
    assert matching_reviewed_original({**tender, "official_id": "other"}, step, record.digest) is None


def home_data():
    row = {"id": "session", "referenceNo": "NIT/123", "closingDate": "17-Dec-2026 06:00 PM",
           "BidOpeningDate": "18-Dec-2026 10:00 AM"}
    return {
        "latestTenders": {"isEnable": True, "latestTendersList": [{**row, "tenderTitle": "Infusion pumps"}]},
        "latestCorregendum": {"isEnable": True, "latestCorregendumList": [
            {**row, "corrigendumTitle": "Extension for infusion pumps"}]},
    }


def test_public_home_session_and_legacy_keys(monkeypatch):
    portal = "https://etenders.chd.nic.in/"
    calls = []
    monkeypatch.setattr(nic_public_home, "check_robots", lambda url, robots: calls.append(url))

    def get(url, **kwargs):
        assert kwargs["referer"] == portal
        if url.endswith("getToken"):
            return b"Server is up"
        return json.dumps({"portalUrl": portal, "code": "chd", "multistatePortal": False}).encode()

    monkeypatch.setattr(nic_public_home, "public_get", get)
    monkeypatch.setattr(nic_public_home, "request_public_page", lambda url, **kw: json.dumps(home_data()).encode())
    page, = ADAPTERS["chandigarh-etenders"].plan()
    result = nic_public_home.fetch_public_home("chandigarh-etenders", page)
    assert calls == [portal, *(portal + nic_public_home.HOME_SERVICE + path for path in
                               ("getToken", "get-home-page-content-by-portal-url", "get-home-page-active-tenders"))]
    original, correction = result.data
    assert original["key"] == stable_hash("tender", "NIT/123", "Infusion pumps", "")
    assert original["categories"] == ["INFUSION_PUMPS"]
    assert correction["categories"] == [] and correction["kind"] == "corrigendum"
    assert original["listed_closing"] == "2026-12-17T18:00:00+05:30"
    assert result.page == page and result.followups == () and result.reported_results is None


@pytest.mark.parametrize("payload,code", [
    (b'{"captchaRequired":true}', "CAPTCHA_REQUIRED"), (b'<input name="captcha">', "CAPTCHA_REQUIRED"),
    (b'{}', "PARSE_ERROR"), (b'{"latestTenders":{"isEnable":false}}', "PARSE_ERROR"),
])
def test_public_home_never_counts_blocked_or_malformed_responses_as_empty(payload, code):
    with pytest.raises(FetchError) as error:
        nic_public_home.parse_public_home(payload, "https://jktenders.gov.in/")
    assert error.value.error_code == code


def test_public_home_rejects_other_portals_unreviewed_pages_and_robots_denial(monkeypatch):
    def denied(*args):
        raise FetchError("ROBOTS_DISALLOWED", "Denied")

    monkeypatch.setattr(nic_public_home, "check_robots", denied)
    monkeypatch.setattr(nic_public_home, "public_get", lambda *a, **k: pytest.fail("Unexpected request"))
    page, = ADAPTERS["jk-etenders"].plan()
    for source, requested, code in [
        ("jk-etenders", page, "ROBOTS_DISALLOWED"),
        ("jk-etenders", PageSpec("latest-home", 1, "https://example.org/"), "UNSUPPORTED_PAGE"),
        ("cppp", page, "UNSUPPORTED_PAGE"),
    ]:
        with pytest.raises(FetchError) as error:
            nic_public_home.fetch_public_home(source, requested)
        assert error.value.error_code == code
