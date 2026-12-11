from datetime import datetime, timezone
from hashlib import sha256
from html import escape

import pytest

from critical_app.adapters import nic_chamba as chamba
from critical_app.adapters.nic_organisations import INDEX_HEADERS, NOTICE_HEADERS, SEARCH_CAPTCHA_LABEL
from critical_app.adapters.types import FetchError

DETAIL_LINK = "/nicgep/app?component=%24DirectLink&page=FrontEndViewTender&service=direct&session=T&sp=SAbc%3D"
BUYER_LINK = "/nicgep/app?component=%24DirectLink_1&page=FrontEndTendersByOrganisation&service=direct&session=T&sp=SDef%3D"
TITLE = "for the procurement of C-Arm for the dpeartment of Orthopeadics"
ISSUER_REFERENCE = "GMC/CBA/C-Arm/-24816-19 dt 23.11.2026"


def table(headers, cells):
    return '<table id="table"><tr>' + "".join(f"<th>{name}</th>" for name in headers) + "</tr><tr>" + "".join(
        f"<td>{cell}</td>" for cell in cells
    ) + "</tr></table>"


def listing(href=DETAIL_LINK, closing="17-Dec-2026 12:00 PM"):
    return table(NOTICE_HEADERS, [
        "1", "25-Nov-2026 03:30 PM", closing, "17-Dec-2026 12:30 PM",
        f'<a href="{escape(href)}">[{TITLE}]</a> [{ISSUER_REFERENCE}][{chamba.REFERENCE}]', chamba.BUYER_CHAIN,
    ])


def field(label, value):
    return f'<td class="td_caption"><b>{label}</b></td><td class="td_field">{value}</td>'


def detail(**overrides):
    values = {
        "Tender Reference Number": ISSUER_REFERENCE,
        "Tender ID": chamba.REFERENCE,
        "Organisation Chain": chamba.BUYER_CHAIN,
        "Title": TITLE,
        "Location": "Pt.JLNGMCH Chamba",
        "Pincode": "176310",
        "Published Date": "25-Nov-2026 03:30 PM",
        "Bid Opening Date": "17-Dec-2026 12:30 PM",
        "Bid Submission Start Date": "04-Dec-2026 05:30 PM",
        "Bid Submission End Date": "17-Dec-2026 12:00 PM",
    }
    values.update(overrides)
    rows = "".join(f"<tr>{field(label, value)}</tr>" for label, value in list(values.items())[:8])
    rows += "<tr>" + "".join(field(label, values[label]) for label in list(values)[8:]) + "</tr>"
    return f'<form id="DisplayTenderDetails"><table>{rows}</table></form>'.encode()


def mock_public_get(monkeypatch, responses):
    calls = []
    robots = []

    def get(url, *, content_type, limit, opener, referer=None):
        calls.append((url, referer, opener))
        return next(responses)

    monkeypatch.setattr(chamba, "public_get", get)
    monkeypatch.setattr(chamba, "check_robots", lambda url, robots_url: robots.append((url, robots_url)))
    return calls, robots


def index():
    return table(INDEX_HEADERS, ["1", chamba.DIRECTORATE, f'<a href="{escape(BUYER_LINK)}">1</a>']).encode() + (
        f'{SEARCH_CAPTCHA_LABEL}<input name="captcha">'.encode()
    )


def test_fresh_follow_uses_same_session_and_only_reports_stable_source(monkeypatch):
    body = detail()
    calls, robots = mock_public_get(monkeypatch, iter((index(), listing().encode(), body)))
    result = chamba.fetch_chamba_submission_window()

    assert result["reference"] == chamba.REFERENCE
    assert result["opens_at"].isoformat() == "2026-12-04T17:30:00+05:30"
    assert result["closes_at"].isoformat() == "2026-12-17T12:00:00+05:30"
    assert result["observed_at"].tzinfo == timezone.utc
    assert result["observed_at"] <= datetime.now(timezone.utc)
    assert result["digest"] == sha256(body).hexdigest()
    assert result["location"] == "Pt.JLNGMCH Chamba"
    assert result["source_url"] == chamba.SOURCE_URL
    assert result["issuer_reference"] == ISSUER_REFERENCE
    urls = [chamba.SOURCE_URL, "https://hptenders.gov.in" + BUYER_LINK, "https://hptenders.gov.in" + DETAIL_LINK]
    assert [(url, referer) for url, referer, _ in calls] == list(zip(urls, [None, *urls[:2]], strict=True))
    assert len({id(opener) for _, _, opener in calls}) == 1
    assert robots == [(url, chamba.ROBOTS_URL) for url in urls]


@pytest.mark.parametrize("overrides", [
    {"Tender ID": "2026_GMCC_148675_1"},
    {"Organisation Chain": chamba.DIRECTORATE},
    {"Bid Submission Start Date": "04-Dec-2026"},
    {"Bid Submission End Date": "03-Dec-2026 12:00 PM"},
])
def test_rejects_different_identity_or_inexact_or_inverted_dates(overrides):
    with pytest.raises(ValueError):
        chamba.parse_chamba_tender_detail(detail(**overrides))


def test_unexpected_captcha_stops_before_following_any_links(monkeypatch):
    body = b'<input name="captcha">'
    calls, _ = mock_public_get(monkeypatch, iter((body,)))
    with pytest.raises(FetchError, match="CAPTCHA") as failure:
        chamba.fetch_chamba_submission_window()
    assert failure.value.error_code == "CAPTCHA_REQUIRED"
    assert len(calls) == 1


def test_refuses_official_date_disagreement(monkeypatch):
    mock_public_get(monkeypatch, iter((index(), listing(closing="17-Dec-2026 11:00 AM").encode(), detail())))
    with pytest.raises(FetchError, match="disagree") as failure:
        chamba.fetch_chamba_submission_window()
    assert failure.value.error_code == "CONFLICTING_EVIDENCE"


def test_rejects_an_unrelated_detail_link():
    with pytest.raises(ValueError, match="recognized public tender details page"):
        chamba.chamba_detail_link(listing("https://unrelated.example" + DETAIL_LINK), 1)
