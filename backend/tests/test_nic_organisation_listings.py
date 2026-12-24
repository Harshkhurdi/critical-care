from datetime import datetime, timezone
from html import escape
from urllib.parse import urljoin

import pytest

from critical_app.adapters import ADAPTERS, FetchError, PageSpec
from critical_app.adapters import nic_organisations as organisations
from critical_app.adapters.listings import stable_hash
from critical_app.source_capabilities import SOURCE_REGISTRY, alternative_routes, direct_available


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


@pytest.mark.parametrize("key,source,chain,tender,title", [
    ("gmc-jammu", "jk-etenders", "Health and Medical Education||Purchase Committe Medical College GMC and AH Jmu",
     "2026_HME_329117_1", "Medical gases"),
    ("gmc-rajouri", "jk-etenders", "Health and Medical Education||State health Society NHM J and K"
     "||District Health Society Rajouri||Govt. District Hospital Rajouri",
     "2026_HME_306458_1", "Plant for Dialysis unit of GMC AH Kheora Raj"),
    ("aimss", SOURCE, f"{ORG}||Atal Institute of Medical Super Specialities Shimla",
     "2025_AIMS_100627_1", "Ultrasound equipment"),
    ("kamla-nehru", SOURCE, f"{ORG}||IGMC Shimla||MS KNSH M and C Shimla",
     "2026_IGMC1_146986_1", "Neonatal transport incubator"),
    ("aiims-central", "cppp", "All India Institute of Medical Science-New Delhi||Store DO - AIIMS New Delhi",
     "2026_AIMSD_927021_1", "Equipment"),
    ("haryana-health", "haryana-etenders", "Haryana Government||Health||Civil Surgeon Hisar",
     "2026_HRY_541458_1", "Consumables and minor equipment"),
])
def test_registry_mirror_resolves_only_reviewed_buyer_listings(monkeypatch, key, source, chain, tender, title):
    route, = (r for r in SOURCE_REGISTRY[key]["mirrors"] if r["kind"] == "nic")
    assert route["publisher"] == source
    adapter = ADAPTERS[source]
    page, = (p for p in adapter.plan_deep() if p.key == "organisation:" + route["checkpoint"])
    assert page in adapter.plan_comprehensive() and page not in adapter.plan()
    parent = chain.split("||")[0]
    assert adapter.assisted_organisation(page) == parent
    href = HREF.replace("&session=T", "").replace("/nicgep/", "/eprocure/" if source == "cppp" else "/nicgep/")
    target = urljoin(page.url, href)
    checked = []
    pages = {
        page.url: index(href, organisation=parent).encode(),
        target: notice(title, chain).replace("2026_GMCC_148679_1", tender).encode(),
    }
    monkeypatch.setattr(organisations, "check_robots", lambda url, _: checked.append(url))
    monkeypatch.setattr(organisations, "public_get", lambda url, **_: pages[url])
    row, = adapter.fetch(page).data
    assert checked == [page.url, target]
    assert row["key"] == stable_hash(source, tender)
    assert row["listed_organisation"] == chain
    assert row["listed_buyer_scopes"] == (
        ["haryana-district-hospitals", key] if key == "haryana-health" else [key]
    )
    assert "delivery_address" not in row

    now = datetime.now(timezone.utc)
    check = dict(url=page.url, started_at=now, completed_at=now, status="completed", observation_count=9, block_code=None)

    def status(tagged):
        result, = (r for r in alternative_routes(key, {}, {(source, page.key): [check]}, tagged, {}, now)
                   if r["publisher"] == source)
        assert result["query"] == parent and result["limit"] == route["description"]
        assert result.get("hold_reasons", []) == ([check["block_code"]] if check["block_code"] else [])
        return result["status"], result["matches"]

    assert status({}) == ("parent_checked", 0)
    matches = {(key, source): {"observations": 1}}
    assert status(matches) == ("observed", 1)
    check["block_code"] = "CAPTCHA_REQUIRED"
    assert status(matches) == ("blocked", 1)


@pytest.mark.parametrize("source,chain,excluded", [
    ("jk-etenders", "Health and Medical Education||State health Society NHM J and K"
     "||District Health Society Rajouri||Govt. District Hospital Rajouri", "gmc-rajouri"),
    ("jk-etenders", "Health and Medical Education||Other committee", "gmc-jammu"),
    (SOURCE, f"{ORG}||IGMC Shimla||Other Store", "kamla-nehru"),
    (SOURCE, f"{ORG}||Atal Institute of Medical Super Specialities Shimla Annex", "aimss"),
    ("haryana-etenders", "Haryana Government||Health||Civil Surgeon Unreviewed", "haryana-health"),
])
def test_unrelated_branches_and_district_records_cannot_identify_institution(source, chain, excluded):
    page = ADAPTERS[source].plan_deep()[0]
    rows = organisations.parse_organisation_notices(
        notice("Procurement for district hospital Rajouri", chain), page, source, chain.split("||")[0], 1,
    )
    assert all(excluded not in row.get("listed_buyer_scopes", ()) for row in rows)


def test_mirrors_keep_direct_policy_and_separate_broader_gem_buyer_queries():
    now = datetime.now(timezone.utc)
    for key, checkpoint, method in [
        ("gmc-jammu", "gmc-jammu-and-associated-hospitals", "buyer-state"),
        ("aiims-central", "aiims", "ministry"),
    ]:
        query, = (r for r in SOURCE_REGISTRY[key]["mirrors"] if r["publisher"] == "gem")
        assert query["checkpoint"] == checkpoint
        assert any(p.key.startswith(f"deep:regional-{checkpoint}:") for p in ADAPTERS["gem"].plan_comprehensive())
        route, = (r for r in alternative_routes(key, {}, {}, {}, {}, now) if r["publisher"] == "gem")
        assert (route["method"], route["scope"], route["status"]) == (method, "related_buyer", "configured_unvalidated")
        assert route["matches"] is None
    assert SOURCE_REGISTRY["haryana-health"]["direct_policy"] == "opt_in"
    for enabled in (False, True):
        source = {"status": "permission_required", "direct_opt_in": enabled}
        assert not direct_available("haryana-health", source, {"haryana-health"})
    assert not alternative_routes("uttarakhand-medical-education", {}, {}, {}, {}, now)
    assert SOURCE_REGISTRY["uttarakhand-medical-education"]["direct_policy"] == "manual"


@pytest.mark.parametrize("bad", ["&session=F", "&session=", "&sp=SDuplicate", "&other=1"])
def test_sessionless_organisation_links_still_reject_unexpected_query_parameters(bad):
    page = ADAPTERS[SOURCE].plan_deep()[0]
    with pytest.raises(ValueError):
        organisations.organisation_link(index(HREF.replace("&session=T", bad)), page.url, ORG)
