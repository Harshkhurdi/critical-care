from dataclasses import replace
from uuid import uuid4

import pytest

from critical_app import scans, scans_worker
from critical_app.adapters import hites
from critical_app.adapters.types import FetchError
from tests.test_foundation import migrate, test_schema  # noqa: F401


TENDER_ID = "T_ID_1789714011388GAQ04zmBc7jVBC4"
DOCUMENT_ID = "TF_ID_17897141807638ojhWNZ56Ykf5bq"
JHAJJAR = next(page for page, term in hites.ARCHIVE_PAGES.items() if term == "Jhajjar")
VENTILATOR = {
    "id": TENDER_ID,
    "type": "Tender",
    "name": "Procurement of M & E Items for Dept. of BMT, NCI, Jhajjar",
    "tenderNo": "HITES/PCD/NCI AIIMS/Equip-III/26-27",
    "tenderDate": 1789344000000,
    "closingDate": 1792022400000,
}
FILE = {
    "id": DOCUMENT_ID,
    "fileName": "Bid Document",
    "fileUrl": "data/HITES/2026/September/ContentDocs/" + DOCUMENT_ID + "/BMTEQUIP3.pdf",
    "tenderDTO": VENTILATOR,
}


def test_hites_uses_public_complete_listing_and_exact_attachment_ids(monkeypatch):
    seen = []

    def fetch(path, headers, referer):
        seen.append((path, headers, referer))
        if path == "/tender":
            return [VENTILATOR, {**VENTILATOR, "id": "1", "name": "Equipment at Bathinda", "tenderNo": "D-1"}], b"{}"
        return [FILE], b"{}"

    monkeypatch.setattr(hites, "fetch_rows", fetch)
    result = hites.ADAPTER.fetch(JHAJJAR)
    assert result.reported_results == 1
    listing = result.data[0]
    assert listing["listing_potential_medical"] is True and not listing["potential_medical"]
    assert result.data[0]["reference"] == VENTILATOR["tenderNo"]
    assert result.data[0]["listed_end_date"] == "2026-10-15"
    documents, = result.followups
    result = hites.ADAPTER.fetch(documents)
    assert {scans.scan_request_host(hites.SOURCE, page) for page in (JHAJJAR, documents)} == {hites.API_HOST}
    assert documents.url == JHAJJAR.url == hites.ARCHIVE_URL
    assert seen == [
        ("/tender", {"type": "Tender", "isArchive": "1", "currentPage": "1", "search": "Jhajjar", "sortOrder": "Desc"}, hites.ARCHIVE_URL),
        ("/tenderFile", {"tenderId": TENDER_ID}, hites.ARCHIVE_URL),
    ]
    assert result.data[0]["url"] == hites.API_ORIGIN + "/" + FILE["fileUrl"]
    assert result.data[0]["potential_medical"] is True
    assert result.data[0]["key"] != listing["key"]
    with pytest.raises(FetchError, match="outside the reviewed HITES searches"):
        hites.ADAPTER.fetch(replace(JHAJJAR, url="https://unrelated.example/"))


def test_hites_flags_only_acquisitions_and_preserves_exact_gem_reference():
    current = {**VENTILATOR, "name": "Procurement of Multipara Patient Monitor Under CCHB",
               "tenderNo": " GEM/2026/B/8302296 dated 21-11-2026 "}
    rows = [
        current,
        {**current, "id": "1", "name": "Maintenance of multiparameter patient monitors"},
        {**current, "id": "2", "name": "Procurement of ventilator circuits"},
        {**current, "id": "3", "name": "Cancellation of multiparameter patient monitor tender"},
    ]
    matched = hites.parse_notices(rows, hites.CURRENT, "")
    assert matched[0]["categories"] == ["PATIENT_MONITORS"]
    assert matched[0]["reference"] == "GEM/2026/B/8302296"
    assert all(not row["categories"] and not row.get("potential_medical") for row in matched[1:])
    assert matched[3]["kind"] == "supplemental" and matched[3]["reference"] is None


def test_hites_rejects_unrelated_attachment_and_invalid_paths():
    notice, = hites.parse_notices([VENTILATOR], JHAJJAR, "Jhajjar")
    with pytest.raises(FetchError, match="different tender"):
        hites.add_documents(notice, [{**FILE, "tenderDTO": {**FILE["tenderDTO"], "id": "2"}}])
    expected = hites.API_ORIGIN + "/" + FILE["fileUrl"]
    assert hites.document_route(expected) == (expected, "pdf")
    assert hites.document_route(expected.replace("BMTEQUIP3", "..%2FBMTEQUIP3")) is None
    assert hites.document_route(expected.replace("api.hllhites.com", "api.hllhites.com.example")) is None
    assert hites.document_route(expected + "?ignored=1") is None


def test_hites_checkpoints_client_pagination_without_skipping_rows(monkeypatch):
    rows = [{**VENTILATOR, "id": str(n), "name": f"Construction in Jhajjar {n}"} for n in range(1, 22)]
    monkeypatch.setattr(hites, "fetch_rows", lambda *args: (rows, b"{}"))
    first = hites.ADAPTER.fetch(JHAJJAR)
    second, = first.followups
    assert first.reported_results == 21
    assert len(first.data) == 20
    assert [n["listing_notice_id"] for n in hites.ADAPTER.fetch(second).data] == ["21"]
    rows.insert(0, {**rows[0], "id": "22"})
    with pytest.raises(FetchError, match="changed this result set"):
        hites.ADAPTER.fetch(second)


def test_hites_quick_queues_verified_pdf_only_and_preserves_canonical_on_replay(test_schema, monkeypatch):
    migrate()
    monkeypatch.setattr(hites, "fetch_rows", lambda path, *_: ([VENTILATOR] if path == "/tender" else [FILE], path.encode()))
    worker_id = uuid4()

    with scans.transaction() as conn:
        conn.execute("INSERT INTO sources(key,name,url) VALUES ('hites','HITES',%s)", (hites.CURRENT_URL,))
        scans.start_scan(conn, mode="quick")
    assert scans_worker.process_one(worker_id)

    with scans.transaction() as conn:
        assert conn.execute("SELECT count(*) FROM tenders").fetchone() == (0,)
        assert conn.execute("SELECT count(*) FROM verification_jobs").fetchone() == (0,)
        assert conn.execute("SELECT host,url FROM scan_pages WHERE status='pending'").fetchall() == [
            (hites.API_HOST, hites.CURRENT_URL),
        ]
        conn.execute("UPDATE scan_hosts SET next_allowed=now()-interval '1 second'")
    assert scans_worker.process_one(worker_id)

    with scans.transaction() as conn:
        canonical, = conn.execute("SELECT id,url FROM tenders").fetchall()
        assert canonical[1] == hites.API_ORIGIN + "/" + FILE["fileUrl"]
        assert conn.execute("SELECT state FROM verification_jobs WHERE tender_id=%s", (canonical[0],)).fetchall() == [("queued",)]
        conn.execute("UPDATE scan_hosts SET next_allowed=now()-interval '1 second'")
        scans.start_scan(conn, mode="quick")
    assert scans_worker.process_one(worker_id)
    with scans.transaction() as conn:
        conn.execute("UPDATE scan_hosts SET next_allowed=now()-interval '1 second'")
    assert scans_worker.process_one(worker_id)
    with scans.transaction() as conn:
        assert conn.execute("SELECT id,url FROM tenders").fetchall() == [canonical]
        assert conn.execute("SELECT count(*) FROM verification_jobs WHERE tender_id=%s", (canonical[0],)).fetchone() == (1,)
        assert conn.execute("SELECT count(*) FROM verification_listing_changes").fetchone() == (0,)


def test_hites_scan_shares_api_host_lease_and_retry_after(test_schema, monkeypatch):
    migrate()
    with scans.transaction() as conn:
        conn.execute("INSERT INTO sources(key,name,url) VALUES ('hites','HITES',%s)", (hites.CURRENT_URL,))
        scan = scans.start_scan(conn)
        conn.execute("""UPDATE scan_hosts SET lease_token=%s,lease_until=now()+interval '1 minute'
            WHERE host=%s""", (uuid4(), hites.API_HOST))
    assert scans_worker.claim_page(uuid4()) is None
    with scans.transaction() as conn:
        conn.execute("UPDATE scan_hosts SET lease_token=NULL,lease_until=NULL WHERE host=%s", (hites.API_HOST,))

    def rate_limited(url, **kwargs):
        assert url == hites.API + '/tender'
        raise FetchError('RATE_LIMITED', 'The source requested a pause.', http_status=429, retry_after_seconds=3600)

    monkeypatch.setattr(hites, 'check_robots', lambda url, robots: None)
    monkeypatch.setattr(hites, 'public_get', rate_limited)
    assert scans_worker.process_one(uuid4())
    with scans.transaction() as conn:
        assert conn.execute("""SELECT host,next_allowed>=now()+interval '59 minutes',lease_token FROM scan_hosts
            """).fetchall() == [(hites.API_HOST, True, None)]
        assert conn.execute("SELECT status,error_code,host,url FROM scan_pages WHERE scan_id=%s", (scan,)).fetchone() == (
            'failed', 'RATE_LIMITED', hites.API_HOST, hites.CURRENT_URL,
        )


def test_hites_respects_preserved_legacy_host_policy(test_schema):
    migrate()
    with scans.transaction() as conn:
        conn.execute("INSERT INTO sources(key,name,url) VALUES ('hites','HITES',%s)", (hites.CURRENT_URL,))
        conn.execute("INSERT INTO scan_hosts(host,block_code) VALUES (%s,'ROBOTS_DISALLOWED')", (hites.PUBLIC_HOST,))
        scan = scans.start_scan(conn)
        assert conn.execute("SELECT status,error_code,host,url FROM scan_pages WHERE scan_id=%s", (scan,)).fetchone() == (
            'failed', 'ROBOTS_DISALLOWED', hites.API_HOST, hites.CURRENT_URL,
        )
        assert conn.execute('SELECT block_code FROM scan_hosts WHERE host=%s', (hites.PUBLIC_HOST,)).fetchone() == (
            'ROBOTS_DISALLOWED',
        )
    assert scans_worker.claim_page(uuid4()) is None


def test_legacy_pending_hites_page_claims_the_api_host(test_schema):
    migrate()
    with scans.transaction() as conn:
        conn.execute("INSERT INTO sources(key,name,url) VALUES ('hites','HITES',%s)", (hites.CURRENT_URL,))
        scan = scans.start_scan(conn)
        conn.execute('INSERT INTO scan_hosts(host) VALUES (%s)', (hites.PUBLIC_HOST,))
        conn.execute('UPDATE scan_pages SET host=%s WHERE scan_id=%s', (hites.PUBLIC_HOST, scan))
        conn.execute('DELETE FROM scan_hosts WHERE host=%s', (hites.API_HOST,))
    claim = scans_worker.claim_page(uuid4())
    assert (claim.host, claim.url) == (hites.API_HOST, hites.CURRENT_URL)
    with scans.transaction() as conn:
        assert conn.execute('SELECT host,lease_token FROM scan_hosts WHERE host=%s', (hites.API_HOST,)).fetchone() == (
            hites.API_HOST, claim.token,
        )
        assert conn.execute('SELECT lease_token FROM scan_hosts WHERE host=%s', (hites.PUBLIC_HOST,)).fetchone() == (None,)


def test_hites_retrieved_pdf_fills_only_the_known_html_placeholder(test_schema, monkeypatch):
    migrate()
    monkeypatch.setattr(hites, "fetch_rows", lambda path, *_: ([VENTILATOR] if path == "/tender" else [FILE], path.encode()))
    page, = hites.ADAPTER.fetch(hites.CURRENT).followups
    document = hites.ADAPTER.fetch(page)
    notice, = document.data
    with scans.transaction() as conn:
        conn.execute("INSERT INTO sources(key,name,url) VALUES ('hites','HITES',%s)", (hites.CURRENT_URL,))
        original_id, = conn.execute("""
            INSERT INTO tenders(identity_namespace,official_id,title,source_key,url)
            VALUES(%s,%s,'Older HITES candidate','hites',%s) RETURNING id
        """, (f"hites:{notice['key']}", notice['reference'], hites.CURRENT_URL)).fetchone()
        assert hites.ADAPTER.persist(conn, document).tender_ids == [str(original_id)]
        assert conn.execute("SELECT id,url FROM tenders").fetchall() == [(original_id, notice["url"])]
        conn.execute("UPDATE tenders SET url='https://api.hllhites.com/existing' WHERE id=%s", (original_id,))
        assert hites.ADAPTER.persist(conn, document).tender_ids == [str(original_id)]
        assert conn.execute("SELECT id,url FROM tenders").fetchall() == [(original_id, "https://api.hllhites.com/existing")]


def test_hites_archive_listing_documents_keep_their_region():
    from critical_app.coverage_matrix import scoped_page_regions

    base = next(page for page in hites.ARCHIVE_PAGES if page.key == "archive:jhajjar")
    paginated = hites.listing_page(base, 2, "a" * 64)
    document = hites.document_page(base, 1, "1060", "b" * 64)
    for spec in (base, paginated, document):
        page = {"source_key": "hites", "page_key": spec.key, "page_number": spec.number, "url": spec.url}
        assert scoped_page_regions(page, {}, {}) == ("haryana",)


def test_hites_pdf_repairs_a_verification_job_initialized_from_an_html_placeholder(test_schema, monkeypatch):
    from critical_app import auto_verify
    from critical_app.database import database_engine

    migrate()
    monkeypatch.setattr(hites, "fetch_rows", lambda path, *_: ([VENTILATOR] if path == "/tender" else [FILE], path.encode()))
    checkpoint, = hites.ADAPTER.fetch(hites.CURRENT).followups
    result = hites.ADAPTER.fetch(checkpoint)
    notice, = result.data
    with scans.transaction() as conn:
        conn.execute("INSERT INTO sources(key,name,url) VALUES ('hites','HITES',%s)", (hites.CURRENT_URL,))
        tender_id, = conn.execute("""
            INSERT INTO tenders(identity_namespace,official_id,title,source_key,url)
            VALUES(%s,%s,'Older HITES candidate','hites',%s) RETURNING id
        """, (f"hites:{notice['key']}", notice["reference"], hites.CURRENT_URL)).fetchone()
        job_id, = conn.execute("""
            INSERT INTO verification_jobs(tender_id,action,initialized)
            VALUES(%s,'verify',true) RETURNING id
        """, (tender_id,)).fetchone()
    with database_engine().begin() as conn:
        auto_verify.add_step(conn, job_id, "document", hites.CURRENT_URL)
    with scans.transaction() as conn:
        hites.ADAPTER.persist(conn, result)
    task = auto_verify.claim()
    assert task and task["step"]["url"] == notice["url"]
    assert task["step"]["kind"] == "document"
    with scans.transaction(snapshot=True) as conn:
        assert conn.execute("SELECT count(*) FROM verification_steps WHERE job_id=%s AND state='blocked'", (job_id,)).fetchone() == (1,)


def test_hites_accepts_the_official_legacy_haryana_archive_id():
    archive = next(page for page in hites.ARCHIVE_PAGES if page.key == "archive:haryana")
    notice, = hites.parse_notices([{
        **VENTILATOR, "id": "TA008", "name": "Supply of equipment for Haryana",
    }], archive, "Haryana")
    assert notice["listing_notice_id"] == "TA008"


def test_hites_recognizes_reviewed_legacy_pdfs_and_tender_enquiry_label():
    notice = {"listing_notice_id": VENTILATOR["id"], "institution_reference": VENTILATOR["tenderNo"],
              "url": hites.ARCHIVE_URL, "unreviewed_related_count": 0}
    legacy = "data/HITES/tenders/_1870299738.pdf"
    hites.add_documents(notice, [{**FILE, "fileUrl": legacy, "fileName": "Bidding Document"},
                                 {**FILE, "fileUrl": "data/HITES/tenders/_1607232199.pdf", "fileName": "Amendment No 2"}])
    assert notice["url"] == hites.API_ORIGIN + "/" + legacy
    assert len(notice["linked_notices"]) == 1
    assert hites.document_route(hites.API_ORIGIN + "/data/HITES/tenders/_36078429.zip") is None
    same_notice = {**notice, "url": hites.CURRENT_URL}
    hites.add_documents(same_notice, [{**FILE, "fileName": "TED"}])
    assert same_notice["url"].startswith(hites.API_ORIGIN)
