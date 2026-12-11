from html import escape

import pytest

from critical_app.adapters import ADAPTERS, FetchError, PageSpec
from critical_app.adapters import nic_organisations as organisations
from critical_app.adapters.listings import stable_hash


SOURCE = "hp-etenders"
ORG = "Directorate of Medical Education and Research"
CHAMBA = f"{ORG}||Pt Jawahar Lal Nehru Government Medical College Chamba||Principal Office"
HREF = (
    "/nicgep/app?component=%24DirectLink_6&page=FrontEndTendersByOrganisation"
    "&service=direct&session=T&sp=SFreshToken%2F88%3D"
)
CAPTCHA_FORM = f'<form method="post"><input name="captchaText">{organisations.SEARCH_CAPTCHA_LABEL}</form>'


def table(headers, rows):
    header = "".join(f"<td>{value}</td>" for value in headers)
    return f'<table id="table"><tr>{header}</tr>{rows}<tr></tr></table>'


def index(href=HREF, count=1, organisation=ORG):
    row = f'<tr><td>1</td><td>{organisation}</td><td><a href="{escape(href)}">{count}</a></td></tr>'
    return CAPTCHA_FORM + table(organisations.INDEX_HEADERS, row)


def notice(title="Procurement of C-Arm for the Orthopaedics department", org=CHAMBA):
    row = (
        '<tr><td>1</td><td>25-Nov-2026 03:30 PM</td><td>17-Dec-2026 12:00 PM</td><td>17-Dec-2026 12:30 PM</td>'
        f'<td><a href="/nicgep/app?page=FrontEndViewTender">[{title}]</a>'
        ' [GMC/CBA/C-Arm/-24816-19 dt 23.11.2026][2026_GMCC_148679_1]</td>'
        f'<td>{org}</td></tr>'
    )
    return table(organisations.NOTICE_HEADERS, row)


def test_organisation_checkpoints_resolve_fresh_get_links_and_use_existing_nic_ids(monkeypatch):
    adapter = ADAPTERS[SOURCE]
    page = adapter.plan_deep()[0]
    assert page in adapter.plan_comprehensive() and page not in adapter.plan()
    assert adapter.accepts_page(page)
    assert not ADAPTERS["haryana-etenders"].accepts_page(page)
    assert not adapter.accepts_page(PageSpec(page.key, page.number, page.url + "&session=T"))

    start, _, _ = page.url.partition("/nicgep/")
    requests, robots = [], []
    first, second = HREF, HREF.replace("FreshToken", "NewToken")

    def get(url, *, content_type, limit, opener, referer=None):
        assert content_type == "text/html" and limit > 0
        requests.append((url, opener, referer))
        if url == page.url:
            return index(first if len(requests) == 1 else second).encode()
        assert url in {start + first, start + second}
        return notice().encode()

    monkeypatch.setattr(organisations, "public_get", get)
    monkeypatch.setattr(organisations, "check_robots", lambda *args: robots.append(args))
    actual = adapter.fetch(page)
    replay = adapter.fetch(page)
    assert actual.data == replay.data and actual.content_fingerprint == replay.content_fingerprint
    assert actual.reported_results == 1
    assert actual.followups == ()
    assert actual.page == page
    assert actual.data == [{
        "key": stable_hash(SOURCE, "2026_GMCC_148679_1"),
        "kind": "tender",
        "reference": "2026_GMCC_148679_1",
        "listed_reference": "GMC/CBA/C-Arm/-24816-19 dt 23.11.2026",
        "listed_organisation": CHAMBA,
        "url": page.url,
        "categories": ["C_ARM"],
        "listed_published": "2026-11-25T15:30:00+05:30",
        "listed_closing": "2026-12-17T12:00:00+05:30",
        "listed_opening": "2026-12-17T12:30:00+05:30",
    }]
    assert requests[0][1] is requests[1][1]
    assert requests[2][1] is requests[3][1]
    assert requests[1][1] is not requests[2][1]
    assert [request[2] for request in requests] == [None, page.url, None, page.url]
    assert [checked_url for checked_url, _ in robots] == [page.url, start + first, page.url, start + second]


def test_missing_organisation_is_an_observed_limit_and_never_submits_the_search(monkeypatch):
    adapter = ADAPTERS[SOURCE]
    page = adapter.plan_deep()[-1]
    monkeypatch.setattr(organisations, "check_robots", lambda *_: None)

    def get(url, **_):
        assert url == page.url
        return index().encode()

    monkeypatch.setattr(organisations, "public_get", get)
    result = adapter.fetch(page)
    assert result.data == [] and result.reported_results is None
    assert "absent from" in result.scope_limit


@pytest.mark.parametrize(("front", "detail", "code"), [
    ('<input name="captchaText">', None, "CAPTCHA_REQUIRED"),
    (index(), '<input name="captchaText">', "CAPTCHA_REQUIRED"),
    (index("https://other.example" + HREF), None, "PARSE_ERROR"),
])
def test_organisation_stops_on_access_challenge_or_unexpected_links(monkeypatch, front, detail, code):
    adapter = ADAPTERS[SOURCE]
    page = adapter.plan_deep()[0]
    monkeypatch.setattr(organisations, "check_robots", lambda *_: None)

    def get(url, **_):
        if url == page.url:
            return front.encode()
        assert detail is not None
        return detail.encode()

    monkeypatch.setattr(organisations, "public_get", get)
    with pytest.raises(FetchError) as error:
        adapter.fetch(page)
    assert error.value.error_code == code


def test_organisation_result_requires_full_count_and_expected_issuer():
    page = ADAPTERS[SOURCE].plan_deep()[0]
    with pytest.raises(ValueError, match="pagination"):
        organisations.parse_organisation_notices(notice(), page, SOURCE, ORG, 2)
    with pytest.raises(ValueError, match="expected issuer"):
        organisations.parse_organisation_notices(notice(org="Different hospital"), page, SOURCE, ORG, 1)
    row, = organisations.parse_organisation_notices(notice("Supply of medical equipment"), page, SOURCE, ORG, 1)
    assert row["potential_medical"] is True and row["categories"] == []
