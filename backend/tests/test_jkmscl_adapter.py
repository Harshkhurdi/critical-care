import pytest

from critical_app.adapters import ADAPTERS, FetchError, PageSpec, listings
from critical_app.adapters.jkmscl import LISTING, SOURCE_KEY, parse_jkmscl


def listing_html(rows):
    return f"""
        <table id="tenderTable">
            <tr><th>Sno</th><th>ENIT no</th><th>Type</th><th>Title</th><th>Closing Date</th><th>Link</th></tr>
            {rows}
        </table>
    """


def test_jkmscl_reads_explicit_reference_span_and_separates_amendment():
    page, = ADAPTERS[SOURCE_KEY].plan()
    supplemental, original = parse_jkmscl(listing_html("""
        <tr><td rowspan="2"></td><td rowspan="2">NIT/JKMSCL/M&amp;E/2026/ 689</td>
            <td>Corrigendum</td><td>Amendment for defibrillators</td><td>21.11.2026</td>
            <td><a href="pdf/changes.pdf">Click to View</a></td></tr>
        <tr><td>NOTICE INVITING BID (NIB)</td><td>Purchase of defibrillator and patient monitor</td>
            <td>25.04.2026 upto 1600 hrs</td><td><a href="pdf/bid notice.pdf">Click to View</a></td></tr>
    """), page)
    assert supplemental["reference"] == original["reference"] == "NIT/JKMSCL/M&E/2026/689"
    assert supplemental["key"] != original["key"]
    assert supplemental["kind"] == "supplemental"
    assert supplemental["categories"] == []
    assert supplemental["listed_end_date"] is None
    assert original["kind"] == "tender"
    assert original["categories"] == ["DEFIBRILLATORS", "PATIENT_MONITORS"]
    assert original["url"] == "https://www.jkmsclbusiness.com/pdf/bid%20notice.pdf"
    assert original["listed_end_date"] == "2026-04-25"
    assert original["listed_closing"] == "2026-04-25T16:00:00+05:30"
    assert original["linked_notices"] == [{
        "label": "Amendment for defibrillators",
        "url": "https://www.jkmsclbusiness.com/pdf/changes.pdf",
    }]
    assert "title" not in original


def test_jkmscl_historical_cancellation_stays_attached_to_its_exact_original():
    page, = ADAPTERS[SOURCE_KEY].plan()
    original, cancellation, evaluation = parse_jkmscl(listing_html("""
        <tr><td rowspan="3"></td><td rowspan="3">NIT/JKMSCL/2026/699</td>
            <td>NOTICE INVITING TENDER</td><td>Dressing and disposable items</td>
            <td rowspan="3">10-08-2026 upto 1600 hrs</td>
            <td><a href="pdf/7000sbd.pdf">Click to View</a></td></tr>
        <tr><td>Tender Cancellation Notice</td><td>Cancellation Notice - NIT/JKMSCL/2026/699</td>
            <td><a href="pdf/dresssingggg.pdf">Click to View</a></td></tr>
        <tr><td>NOTICE</td><td>Evaluation of technical bids</td>
            <td><a href="pdf/evaluation.pdf">Click to View</a></td></tr>
    """), page)
    assert original["reference"] == cancellation["reference"] == evaluation["reference"] == "NIT/JKMSCL/2026/699"
    assert original["listed_end_date"] == "2026-08-10"
    assert original["categories"] == cancellation["categories"] == evaluation["categories"] == []
    assert [link["url"] for link in original["linked_notices"]] == [cancellation["url"]]


def test_jkmscl_candidates_require_matching_equipment_and_official_evidence():
    page, = ADAPTERS[SOURCE_KEY].plan()
    generic, criticalcare, external = parse_jkmscl(listing_html("""
        <tr><td></td><td>JKMSCL/ME/2026/1</td><td>TENDER</td>
            <td>Purchase of Multichannel Monitor</td><td>30.05.2026</td>
            <td><a href="pdf/generic.pdf">Click to View</a></td></tr>
        <tr><td></td><td>JKMSCL/Criticalcare/2026/02</td><td>INVITATION FOR BIDS (IFB)</td>
            <td>Purchase of Multichannel Monitor</td><td>27.05.2026 upto 11.00 A.M</td>
            <td><a href="pdf/monitor.pdf">Click to View</a></td></tr>
        <tr><td></td><td>JKMSCL/ME/2026/3</td><td>TENDER</td>
            <td>Purchase of Syringe Pumps</td><td>030.05.2026 upto 1600 hrs</td>
            <td><a href="//example.test/pdf/pump.pdf">Click to View</a></td></tr>
        <tr><td></td><td>JKMSCL/ME/2026/4</td><td>TENDER</td>
            <td>Purchase of Ventilators for AIIMS Jammu</td><td>27.05.2026</td>
            <td><a href="pdf/jammu.pdf">Click to View</a></td></tr>
    """), page)
    assert generic["categories"] == []
    assert generic["listed_closing"] is None
    assert criticalcare["categories"] == ["PATIENT_MONITORS"]
    assert criticalcare["listed_closing"] == "2026-05-27T11:00:00+05:30"
    assert external["categories"] == []
    assert external["url"] == LISTING
    assert external["listed_end_date"] is None


def test_jkmscl_generic_and_central_monitor_candidates_require_original_notice_links():
    page, = ADAPTERS[SOURCE_KEY].plan()
    purchase, monitor, amendment, unlinked = parse_jkmscl(listing_html("""
        <tr><td></td><td>JKMSCL/ME/2026/1</td><td>TENDER</td>
            <td>Supply of medical equipment</td><td>30.05.2026</td>
            <td><a href="pdf/equipment.pdf">Click to View</a></td></tr>
        <tr><td></td><td>JKMSCL/ME/2026/2</td><td>TENDER</td>
            <td>Central Monitoring System</td><td>30.05.2026</td>
            <td><a href="pdf/monitor.pdf">Click to View</a></td></tr>
        <tr><td></td><td>JKMSCL/ME/2026/3</td><td>Corrigendum</td>
            <td>Supply of medical equipment</td><td>30.05.2026</td>
            <td><a href="pdf/changes.pdf">Click to View</a></td></tr>
        <tr><td></td><td>JKMSCL/ME/2026/4</td><td>TENDER</td>
            <td>Supply of medical equipment</td><td>30.05.2026</td><td></td></tr>
    """), page)
    assert purchase["categories"] == [] and purchase["potential_medical"] is True
    assert monitor["categories"] == ["PATIENT_MONITORS"]
    assert all(not notice["categories"] and "potential_medical" not in notice for notice in (amendment, unlinked))


def test_jkmscl_checks_robots_and_rejects_unreviewed_pages(monkeypatch):
    adapter = ADAPTERS[SOURCE_KEY]
    page, = adapter.plan()
    with pytest.raises(FetchError, match="outside the verified listing"):
        adapter.fetch(PageSpec(page.key, page.number, f"{LISTING}?page=2"))

    def check_rules(url, robots_url):
        assert (url, robots_url) == (LISTING, "https://www.jkmsclbusiness.com/robots.txt")
        raise FetchError("ROBOTS_DISALLOWED", "Robots disallows the listing.")

    def unexpected_get(*args, **kwargs):
        pytest.fail("Fetched the listing after robots disallowed it")

    monkeypatch.setattr(listings, "check_robots", check_rules)
    monkeypatch.setattr(listings, "public_get", unexpected_get)
    with pytest.raises(FetchError) as disallowed:
        adapter.fetch(page)
    assert disallowed.value.error_code == "ROBOTS_DISALLOWED"


def test_jkmscl_changed_table_fails_instead_of_reporting_no_notices():
    page, = ADAPTERS[SOURCE_KEY].plan()
    with pytest.raises(ValueError, match="headers changed"):
        parse_jkmscl(listing_html("").replace("Closing Date", "Start Date"), page)
    with pytest.raises(ValueError, match="No original notices"):
        parse_jkmscl(listing_html(""), page)
