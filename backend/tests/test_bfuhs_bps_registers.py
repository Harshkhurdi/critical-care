from html import escape
import re

import pytest

from critical_app.adapters import haryana_bps as bps, punjab_bfuhs as bfuhs, punjab_haryana_forms as forms
from critical_app.adapters.listings import stable_hash
from critical_app.adapters.types import FetchError, PageSpec
from critical_app.reviewed_originals import matching_reviewed_original
from critical_app.reviewed_punjab_haryana import BINDINGS


def register(path, table_id, headings, rows):
    header = "".join(f"<th>{h}</th>" for h in headings)
    return (
        f'<form id="form1" method="post" action="./{path}">'
        '<input type="hidden" name="__VIEWSTATE" value="fresh-state">'
        '<input type="hidden" name="__VIEWSTATEGENERATOR" value="generator">'
        '<input type="hidden" name="__EVENTVALIDATION" value="event">'
        f'<table id="{table_id}"><tr>{header}</tr>{rows}</table></form>'
    )


def university_html(entries):
    rows = "".join(
        f"<tr><td>{serial}</td><td>04-06-2026</td><td>{escape(title)}</td>"
        f"""<td><a href="javascript:__doPostBack('ctl00$ContentPlaceHolder1$gridview_notices$ctl{i:02d}$Viewit','')">View</a></td></tr>"""
        for i, (serial, title) in enumerate(entries, 2)
    )
    return register("tenderview.aspx", "ContentPlaceHolder1_gridview_notices", bfuhs.HEADERS, rows)


def bps_html(number, titles, buttons=()):
    rows = "".join(
        f"<tr><td>{index}</td><td>{escape(title)}</td>"
        f'<td><a href="rwe/documents/Doc_{index:010x}.pdf">Download</a></td></tr>'
        for index, title in enumerate(titles, (number - 1) * 25 + 1)
    )
    if buttons:
        pager = "".join(
            f"""<td><a href="javascript:__doPostBack('ctl00$ContentPlaceHolder1$gvData','Page${n}')">{n}</a></td>"""
            for n in buttons
        )
        rows += (f'<tr class="pgr"><td colspan="3"><table><tr><td><span>{number}</span></td>{pager}'
                 '</tr></table></td></tr>')
    return register("news-details.aspx", "ContentPlaceHolder1_gvData", bps.HEADERS, rows)


def responses(monkeypatch, *pages):
    bodies = iter(page.encode() for page in pages)
    calls = []
    monkeypatch.setattr(forms, "check_robots", lambda url, robots: calls.append((url, robots)))
    monkeypatch.setattr(forms, "public_get", lambda url, **kw: next(bodies))

    def post(url, fields, **kwargs):
        assert url == kwargs["referer"]
        assert fields["__VIEWSTATE"] == "fresh-state"
        calls.append((fields["__EVENTTARGET"], fields["__EVENTARGUMENT"]))
        return next(bodies)

    monkeypatch.setattr(forms, "public_form_post", post)
    return calls


def test_university_matches_published_button_to_original_and_separates_accessories(monkeypatch):
    html = university_html([
        (5510, "Purchase of ventilator flow sensor"),
        (5509, "Accessories for Multipara Monitor at Guru Gobind Singh Medical Hospital, Faridkot"),
        (5508, "Extension for defibrillators at GGSMCH"),
        (5010, "Quotation for Purchase of Equipment"),
    ])
    url = "https://examination.bfuhsonline.ac.in/OnlineTender/tender/2026/Tender_5010.pdf"
    calls = responses(monkeypatch, html, f"<script>window.open('{url}?time=11/12/2026 12:40:06');</script>")
    page = bfuhs.ADAPTER.fetch(bfuhs.PAGE)
    assert page.reported_results == 4
    assert calls == [(bfuhs.LISTING, "https://examination.bfuhsonline.ac.in/robots.txt"), (bfuhs.view_target(3), "")]
    sensor, monitor, amendment, candidate = page.data
    assert all(not row["categories"] and not row.get("potential_medical") for row in page.data[:3])
    assert sensor["listing_institution"] == "bfuhs"
    assert monitor["listing_institution"] == amendment["listing_institution"] == "ggsmch"
    assert amendment["kind"] == "supplemental"
    assert candidate["potential_medical"] and candidate["url"] == url
    assert candidate["listed_published_date"] == "2026-06-04" and not candidate.get("listed_end_date")
    assert candidate["key"] == stable_hash("bfuhs", "5010")
    assert "fresh-state" not in str(page)


@pytest.mark.parametrize("change", [
    lambda html: html.replace("ctl02", "ctl03"),
    lambda html: html.replace("04-06-2026", "31-02-2026"),
    lambda html: html.replace("<td>5011</td>", "<td>5010</td>"),
    lambda html: html.replace("</table>", ""),
])
def test_university_rejects_unbound_or_incomplete_rows(change):
    html = university_html([(5011, "Purchase of equipment"), (5010, "Other notice")])
    with pytest.raises(ValueError):
        bfuhs.parse_register(change(html), bfuhs.PAGE)


@pytest.mark.parametrize("suffix", ["2026/Tender_5011.pdf", "2025/Tender_5010.pdf", "2026/Tender_5010.pdf?key=bad"])
def test_university_rejects_wrong_document(monkeypatch, suffix):
    url = f"https://examination.bfuhsonline.ac.in/OnlineTender/tender/{suffix}"
    responses(monkeypatch, university_html([(5010, "Purchase of a ventilator")]), f"window.open('{url}')")
    with pytest.raises(FetchError) as error:
        bfuhs.ADAPTER.fetch(bfuhs.PAGE)
    assert error.value.error_code == "PARSE_ERROR"


def test_bps_resumes_on_a_published_group_boundary_and_keeps_only_procurement(monkeypatch):
    titles = ["Recruitment notice"] * 25
    calls = responses(
        monkeypatch,
        bps_html(1, titles, (2, 3, 11)),
        bps_html(11, titles, (10, 12)),
        bps_html(12, ["Recruitment notice", "E-quotation for multipara monitor and defibrillator",
                      "Quotation for repairing of ventilators", "Quotation for stand for multipara monitor",
                      "E-quotation for disposable ventilator circuit", "Extension for quotation of C-Arm"], (11,)),
    )
    result = bps.ADAPTER.fetch(bps.listing_page(12))
    assert calls == [(bps.LISTING, "https://bpsgmckhanpur.ac.in/robots.txt"),
                     (bps.TARGET, "Page$11"), (bps.TARGET, "Page$12")]
    assert result.reported_results == 6 and not result.followups and len(result.data) == 5
    assert result.data[0]["categories"] == ["DEFIBRILLATORS", "PATIENT_MONITORS"]
    assert all(not n["categories"] for n in result.data[1:])
    assert result.data[-1]["kind"] == "supplemental"
    assert not any(row.get("listed_end_date") for row in result.data)


def test_bps_initial_page_advances_only_on_reviewed_control(monkeypatch):
    html = bps_html(1, ["Sealed quotation for equipment"] * 25, (2, 3))
    responses(monkeypatch, html)
    assert bps.ADAPTER.fetch(bps.ADAPTER.plan()[0]).followups == (bps.listing_page(2),)
    for edited in (html.replace("Page$2", "Delete$2"), html.replace("<td>2</td>", "<td>1</td>"),
                   html.replace("rwe/documents/", "https://unrelated.example/")):
        with pytest.raises(ValueError):
            bps.parse_news(edited, 1)


@pytest.mark.parametrize("adapter", [bps.ADAPTER, bfuhs.ADAPTER])
def test_registers_stop_on_challenge_or_offsite_checkpoint(monkeypatch, adapter):
    calls = responses(monkeypatch, '<input name="captcha">')
    with pytest.raises(FetchError) as invalid:
        adapter.fetch(PageSpec(adapter.plan()[0].key, 1, "https://unrelated.example"))
    assert invalid.value.error_code == "UNSUPPORTED_PAGE" and not calls
    with pytest.raises(FetchError) as blocked:
        adapter.fetch(adapter.plan()[0])
    assert blocked.value.error_code == "CAPTCHA_REQUIRED"


def test_reviewed_evidence_uses_matching_bps_and_bfuhs_listing_identity():
    assert len({entry["digest"] for entry in BINDINGS}) == len(BINDINGS) == 5
    for entry in BINDINGS:
        source, url = entry["source"], entry["url"]
        if source == "bps-gmc":
            key = stable_hash(source, url)
            assert entry["lines"] == (("Multipara Monitor", "PATIENT_MONITORS", 2),
                                      ("Defibrillator", "DEFIBRILLATORS", 1))
            assert "Haibatpur, Jind" in entry["delivery_clause"]
            route = bps.document_route
        else:
            assert source == "bfuhs" and not entry["lines"]
            key = stable_hash(source, bfuhs.PDF.fullmatch(url)[2])
            route = bfuhs.document_route
        assert entry["listing_id"] == key[:16] and re.fullmatch("[0-9a-f]{64}", entry["digest"])
        assert route(url) == (url, "pdf")
        tender = {"source_key": source, "url": url, "official_id": key[:16], "verified_reference": None}
        step = {"kind": "document", "url": url}
        assert matching_reviewed_original(tender, step, entry["digest"]).reference == entry["reference"]
        assert matching_reviewed_original(tender, step, "0" * 64) is None
        assert matching_reviewed_original({**tender, "official_id": "different"}, step, entry["digest"]) is None
        assert matching_reviewed_original(tender, {**step, "kind": "related"}, entry["digest"]) is None
        for altered in (url + "?other=1", url + "#test", url.replace("https://", "https://x.example/")):
            assert route(altered) is None


def test_equipment_with_accessories_is_distinct_from_accessories_alone():
    titles = ["Quotation for defibrillator with accessories", "Quotation for defibrillator accessories"]
    haryana, _, _ = bps.parse_news(bps_html(1, titles), 1)
    punjab = bfuhs.parse_register(university_html(enumerate(titles, 10)), bfuhs.PAGE)
    for notices in (haryana, punjab):
        assert [row["categories"] for row in notices] == [["DEFIBRILLATORS"], []]
