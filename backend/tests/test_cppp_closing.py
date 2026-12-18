from datetime import datetime
from html import escape

import pytest

from critical_app.adapters import ADAPTERS, FetchError, PageSpec
from critical_app.adapters import nic_portal

SECOND_HREF = (
    "/eprocure/app?component=%24TablePages.linkPage&page=FrontEndListTendersbyDate"
    "&service=direct&session=T&sp=AFrontEndListTendersbyDate%2Ctable&sp=2"
)


def closing_html(day, *, starts=1, link=SECOND_HREF):
    date = datetime.fromisoformat(day).strftime("%d-%b-%Y")
    headers = "".join(f"<td>{name}</td>" for name in nic_portal.CLOSING_HEADERS)
    pagination = f'<tr><td><a href="{escape(link)}">2</a></td></tr>' if link else ""
    return f"""<table id="table">
        <tr>{headers}</tr>
        <tr><td>{starts}.</td><td>{date} 08:30 AM</td><td>{date} 02:00 PM</td><td>{date} 03:00 PM</td>
        <td><a href="session-only">[Supply of infusion pumps]</a> [INF/123][2026_HOSP_567890_1]</td>
        <td>A Hospital||Procurement</td></tr>{pagination}</table>"""


def test_closing_page_is_comprehensive_only_and_pagination_stays_in_the_anonymous_session(monkeypatch):
    adapter = ADAPTERS["cppp"]
    quick, = adapter.plan()
    comprehensive = adapter.plan_comprehensive()
    first = comprehensive[0]
    day = datetime.now(nic_portal.IST).date().isoformat()
    assert quick.key == "latest-home"
    # CPPP also has reviewed organisation searches now. Its dated closing
    # scope still belongs only to Comprehensive, not Quick or Standard Deep.
    assert not any(page.key.startswith("closing-today:") for page in adapter.plan_deep())
    assert comprehensive[1:] == adapter.plan_deep()
    assert first == nic_portal.closing_page("cppp", day, 1)

    requests = []
    robots = []
    second_url = f"https://eprocure.gov.in{SECOND_HREF}"

    def get(url, *, content_type, limit, opener, referer):
        requests.append((url, opener, referer))
        assert content_type == "text/html" and limit > 0
        if url == second_url:
            return closing_html(day, starts=11).encode()
        return closing_html(day).encode()

    monkeypatch.setattr(nic_portal, "public_get", get)
    monkeypatch.setattr(nic_portal, "check_robots", lambda url, robots_url: robots.append((url, robots_url)))
    fetched = adapter.fetch(first)
    second, = fetched.followups
    assert second == nic_portal.closing_page("cppp", day, 2)
    assert second.url == first.url
    assert adapter.accepts_page(second)
    assert not adapter.accepts_page(PageSpec(second.key, second.number, second_url))
    assert not adapter.accepts_page(nic_portal.closing_page("cppp", day, 3))
    next_page = adapter.fetch(second)
    assert next_page.followups == ()
    same_session = requests[1][1]
    assert requests[1:] == [(first.url, same_session, None), (second_url, same_session, first.url)]
    assert requests[0][1] is not same_session
    assert robots == [(url, "https://eprocure.gov.in/robots.txt") for url in (first.url, first.url, second_url)]

    notice, = next_page.data
    assert notice["key"] == fetched.data[0]["key"]
    assert notice["reference"] == "2026_HOSP_567890_1"
    assert notice["listed_reference"] == "INF/123"
    assert notice["listed_organisation"] == "A Hospital||Procurement"
    assert notice["listed_closing"] == f"{day}T14:00:00+05:30"
    assert notice["categories"] == ["INFUSION_PUMPS"]
    assert notice["url"] == first.url


def test_closing_page_rejects_foreign_links_stale_dates_and_missing_ordinals(monkeypatch):
    adapter = ADAPTERS["cppp"]
    day = "2026-11-25"
    foreign_link = f"https://example.test{SECOND_HREF}"
    rows, link = nic_portal.parse_closing(closing_html(day, link=foreign_link), "cppp", day, 1)
    assert rows and link is None
    with pytest.raises(ValueError, match="outside the planned IST day"):
        nic_portal.parse_closing(closing_html(day), "cppp", "2026-11-26", 1)
    with pytest.raises(ValueError, match="unexpected row layout or page number"):
        nic_portal.parse_closing(closing_html(day), "cppp", day, 2)

    def unexpected_robots(*args):
        pytest.fail("An expired checkpoint should not contact the portal")

    monkeypatch.setattr(nic_portal, "check_robots", unexpected_robots)
    with pytest.raises(FetchError) as expired:
        adapter.fetch(nic_portal.closing_page("cppp", "1900-01-01", 1))
    assert expired.value.error_code == "LISTING_WINDOW_EXPIRED"


def test_closing_page_stops_on_captcha(monkeypatch):
    adapter = ADAPTERS["cppp"]
    first = adapter.plan_comprehensive()[0]
    monkeypatch.setattr(nic_portal, "check_robots", lambda *args: None)
    monkeypatch.setattr(nic_portal, "public_get", lambda *args, **kwargs: b'<input id="captchaText">')
    with pytest.raises(FetchError) as blocked:
        adapter.fetch(first)
    assert blocked.value.error_code == "CAPTCHA_REQUIRED"


@pytest.mark.parametrize("source, path", [
    ("cppp-epublish", "/epublish/app"),
    ("punjab-eproc", "/nicgep/app"),
    ("chandigarh-etenders", "/nicgep/app"),
    ("hp-etenders", "/nicgep/app"),
    ("jk-etenders", "/nicgep/app"),
    ("haryana-etenders", "/nicgep/app"),
    ("uttarakhand-etenders", "/nicgep/app"),
])
def test_closing_pages_keep_each_portals_own_observed_link(source, path):
    day = datetime.now(nic_portal.IST).date().isoformat()
    adapter = ADAPTERS[source]
    first = adapter.plan_comprehensive()[0]
    assert first == nic_portal.closing_page(source, day, 1)
    html = closing_html(day, link=SECOND_HREF.replace("/eprocure/app", path))
    _, second_url = nic_portal.parse_closing(html, source, day, 1)
    assert second_url == first.url.partition("?")[0] + "?" + SECOND_HREF.partition("?")[2]
    _, foreign = nic_portal.parse_closing(closing_html(day), source, day, 1)
    assert foreign is None
    assert not adapter.accepts_page(nic_portal.closing_page("cppp", day, 2))


def test_nic_closing_date_keeps_jammu_buyers_and_accepts_source_ending_on_page_one():
    day = datetime.now(nic_portal.IST).date().isoformat()
    html = closing_html(day, link=None).replace("A Hospital||Procurement", "AIIMS Jammu||Procurement")
    rows, next_url = nic_portal.parse_closing(html, "chandigarh-etenders", day, 1)
    assert rows[0]["listed_organisation"] == "AIIMS Jammu||Procurement"
    assert rows[0]["categories"] == ["INFUSION_PUMPS"]
    assert next_url is None


@pytest.mark.parametrize("title, categories, potential", [
    ("Supply of medical equipment", [], True),
    ("Central Monitoring System", ["PATIENT_MONITORS"], False),
    ("Annual maintenance of hospital equipment", [], False),
    ("Corrigendum for supply of infusion pumps", [], False),
])
def test_nic_closing_equipment_signals_are_limited_to_original_notices(title, categories, potential):
    day = datetime.now(nic_portal.IST).date().isoformat()
    html = closing_html(day, link=None).replace("Supply of infusion pumps", title)
    rows, _ = nic_portal.parse_closing(html, "cppp", day, 1)
    assert rows[0]["categories"] == categories
    assert rows[0].get("potential_medical", False) is potential


def test_priority_portal_follows_only_the_visible_weekly_tab_and_pager(monkeypatch):
    adapter = ADAPTERS["uttarakhand-etenders"]
    today, week = adapter.plan_comprehensive()[:2]
    day = datetime.now(nic_portal.IST).date().isoformat()
    endpoint = nic_portal.PORTALS["uttarakhand-etenders"]
    hidden = {"component": "ListTendersbyDate", "page": "FrontEndListTendersbyDate", "service": "direct",
              "session": "T", "submitmode": "", "submitname": "", "formids": "public", "seedids": "",
              "tokenSecret": "public-form-fixture"}
    controls = "".join(f'<input type="hidden" name="{key}" value="{value}">' for key, value in hidden.items())
    landing = (f'<form method="post" action="/nicgep/app" id="ListTendersbyDate">{controls}'
               '<select name="typeSearch"><option value="0" selected="selected">Bid Submission Closing</option></select>'
               '<a id="LinkSubmit_0" href="javascript:tapestry.form.submit(\'ListTendersbyDate\', \'LinkSubmit_0\');">'
               'Closing within 7 days</a></form>')
    label = '<td class="pageheader">Tenders/Auctions Closing within 7 Days</td>'
    pager = SECOND_HREF.replace("/eprocure/app", "/nicgep/app")
    calls = []

    def get(url, **options):
        calls.append(("get", url, options["opener"]))
        if url == today.url:
            return landing.encode()
        assert url == endpoint.partition("/nicgep")[0] + pager
        return (label + closing_html(day, starts=11, link=None)).encode()

    def post(url, fields, **options):
        calls.append(("post", url, options["opener"]))
        assert url == endpoint
        assert dict(fields)["typeSearch"] == "0"
        assert dict(fields)["submitname"] == "LinkSubmit_0"
        return (label + closing_html(day, link=pager)).encode()

    monkeypatch.setattr(nic_portal, "check_robots", lambda *_: None)
    monkeypatch.setattr(nic_portal, "public_get", get)
    monkeypatch.setattr(nic_portal, "public_form_post", post)
    second, = adapter.fetch(week).followups
    assert second == nic_portal.week_page(adapter.source, day, 2)
    assert adapter.fetch(second).followups == ()
    assert calls[-3][2] is calls[-2][2] is calls[-1][2]
    assert not ADAPTERS["cppp"].accepts_page(nic_portal.week_page("cppp", day, 1))
    assert not adapter.accepts_page(nic_portal.week_page(adapter.source, day, 6))
    monkeypatch.setattr(nic_portal, "public_get", lambda *args, **kwargs: b'<input type="text" name="captchaText">')
    with pytest.raises(FetchError) as blocked:
        adapter.fetch(week)
    assert blocked.value.error_code == "CAPTCHA_REQUIRED"


def test_evening_empty_closing_page_needs_the_exact_official_scope_and_marker():
    html = '<td class="pageheader">Tenders/Auctions Closing Today</td><span class="error" >No Tenders found.</span>'
    assert nic_portal.parse_closing(html, "hp-etenders", "2026-11-27", 1) == ([], None)
    with pytest.raises(ValueError):
        nic_portal.parse_closing(html, "hp-etenders", "2026-11-27", 2)
    with pytest.raises(ValueError):
        nic_portal.parse_closing(html.replace("Closing Today", "Active Tenders"), "hp-etenders", "2026-11-27", 1)
