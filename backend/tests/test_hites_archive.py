"""Regression tests for historical HITES archive provenance and per-bid amendments."""

from functools import partial
from io import BytesIO
from zipfile import ZipFile

import pymupdf
import pytest

from critical_app import scans
from critical_app.adapters import hites, hites_archive
from critical_app.adapters.listings import stable_hash
from critical_app.adapters.types import FetchError
from critical_app.documents import read_protected_original
from tests.test_foundation import migrate, test_schema  # noqa: F401


PARENT = {
    "id": hites_archive.PARENT_ID, "type": "Tender", "name": hites_archive.PARENT_TITLE,
    "tenderNo": hites_archive.PARENT_LABEL,
}
REFERENCES = [f"GEM/2023/B/{3_020_000 + number}" for number in range(1, 17)]
JHAJJAR = next(page for page, term in hites.ARCHIVE_PAGES.items() if term == "Jhajjar")
GE_M_TITLE = "Portable Ventilator"


def make_pdf(text):
    with pymupdf.open() as pdf:
        page = pdf.new_page(height=1300)
        assert page.insert_textbox(pymupdf.Rect(22, 18, 574, 1280), text, fontsize=8) >= 0
        return pdf.tobytes()


def make_zip(members):
    result = BytesIO()
    with ZipFile(result, mode="w") as archive:
        for name, body in members.items():
            archive.writestr(name, body)
    return result.getvalue()


def buyer_terms_url(reference):
    return (
        "https://fulfilment.gem.gov.in/contract/slafds?fileDownloadPath=SLA_UPLOAD_PATH/2023/Jan/"
        + reference.replace("/", "_") + "/CLM0010/terms.docx"
    )


def bid_file(reference, quantity):
    terms = buyer_terms_url(reference)
    body = (
        "Bid End Date/Time/Bid end time\n15-02-2023 15:00:00\n"
        "Organisation Name/Buyer organization\nHll Infra Tech Services Limited\n"
        f"Total Quantity/Quantity\n{quantity}\nItem Category/Equipment\n{GE_M_TITLE} (Q3)\n"
        "Minimum Average Annual Turnover is covered by the offer.\n"
        f"Bid Number/Bid reference\n{reference}\nDated/Date: 23-01-2023\n"
        "Consignee\nReporting/Officer/Recipient\nAddress/Destination\nQuantity/Units\nDelivery Days/Days\nS.No\n"
        f"1\nReporting Person\n110029,Ansari Nagar, New\nDelhi\n{quantity}\n60"
    )
    with pymupdf.open(stream=make_pdf(body), filetype="pdf") as pdf:
        pdf[0].insert_link({"kind": pymupdf.LINK_URI, "from": pymupdf.Rect(10, 500, 30, 525), "uri": terms})
        return b"    " + pdf.tobytes()


def dated_amendment(number, published, reference, outcome):
    return make_pdf(
        f"Amendment No. {number}\n{published}\nNCI-AIIMS (Jhajjar Campus)\n"
        f"Existing\nAmended as\nBid End\n1\n{reference}\n18.02.2023\n@ 15:00\n18-02-2023\n@ 15:30\n"
        + outcome
    )


@pytest.fixture
def official_archive(monkeypatch):
    tender_list = make_pdf(
        "NCI-AIIMS, Jhajjar\nGeM Bid Number\n"
        + "\n".join(f"{n}\n{GE_M_TITLE}\n{n}\n{ref}\n23.01.2023\n30.01.2023"
                    for n, ref in enumerate(REFERENCES, 1))
    )
    bids = {ref.replace("/", "_") + f"_{GE_M_TITLE}.pdf": bid_file(ref, n)
            for n, ref in enumerate(REFERENCES, 1)}
    response_name = REFERENCES[0].replace("/", "_") + "_Response.pdf"
    terms = make_zip({"word/document.xml": (
        '<w:document xmlns:w="http://schemas.openxmlformats.org/wordprocessingml/2006/main"><w:body>'
        + "".join(f"<w:p><w:r><w:t>{paragraph}</w:t></w:r></w:p>" for paragraph in (
            "Part V: Required Terms of Delivery and Destination.", "Free Delivery at Consignee Site",
            "The Consignee details are as under but the supplier is required to deliver the goods at the"
            " designated site in the floor and building of concerned Departments:",
            "The Director,", "National Cancer Institute - AIIMS (Jhajjar Campus)", "Badsha Village",
            "Jhajjar, Haryana", "Price Tender: Price Schedule(s) as per prescribed format provided in the portal.",
        ))
        + "</w:body></w:document>"
    ).encode()})
    roles = {
        "tender_list": ("Tender List", "pdf", tender_list),
        "bid_archive": ("Bid Document", "zip", make_zip(bids)),
        "pre_bid_response": ("Response to pre bid", "zip", make_zip({response_name: make_pdf("Reply to pre bid")})),
        "technical_amendment": ("Amendment", "zip", make_zip({
            response_name: make_pdf(f"Ref.: GeM Bid No {REFERENCES[0]}\nAmendment No. 5"),
        })),
        "dated_amendment": ("Amendment 9", "pdf", dated_amendment(
            9, "19.07.2023", REFERENCES[0], "04-08-2023\n@15:00\n04-08-2023\n@15:30",
        )),
    }
    cancellation = dated_amendment(
        6, "01.05.2023", REFERENCES[1], "Tender cancelled due to\nadministrative reason",
    )
    rows, raw = [], {}
    for identity, role in hites_archive.REVIEWED_ROLE.items():
        label, suffix, contents = roles[role]
        if identity == "4910":
            label, contents = "Amendment 6", cancellation
        path = f"data/HITES/tenders/_{identity}.{suffix}"
        rows.append({"id": identity, "tenderDTO": PARENT, "fileName": label, "fileUrl": path})
        raw[f"{hites_archive.ORIGIN}/{path}"] = contents
    monkeypatch.setattr(hites, "fetch_rows", lambda path, *_: (([PARENT] if path == "/tender" else rows), b"{}"))
    monkeypatch.setattr(hites_archive, "check_robots", lambda *_: None)
    monkeypatch.setattr(hites_archive, "public_get", lambda url, **_: raw[url])
    return rows, raw, bids, {buyer_terms_url(ref): terms for ref in REFERENCES}


def test_hites_archive_rejects_foreign_parent_before_download(official_archive, monkeypatch):
    rows, _, _, terms = official_archive
    monkeypatch.setattr(hites_archive, "public_get", lambda *_args, **_kwargs: pytest.fail("foreign file was fetched"))
    wrong = [{**rows[0], "tenderDTO": {**PARENT, "id": "1060"}}, *rows[1:]]
    with pytest.raises(FetchError, match="reviewed publication"):
        hites_archive.inspect_archive(wrong, hites.ARCHIVE_URL, retrieve_reviewed_attachment=terms.__getitem__)


def test_hites_archive_rejects_member_with_another_bid_on_the_cover(official_archive):
    rows, raw, bids, terms = official_archive
    key = next(iter(bids))
    bids[key] = bid_file(REFERENCES[1], 1)
    raw["https://api.hllhites.com/data/HITES/tenders/_4469.zip"] = make_zip(bids)
    with pytest.raises(FetchError, match="reviewed publication"):
        hites_archive.inspect_archive(rows, hites.ARCHIVE_URL, retrieve_reviewed_attachment=terms.__getitem__)


def test_hites_archive_defers_gem_attachments_without_a_separate_retriever(official_archive, monkeypatch):
    monkeypatch.setattr(hites_archive, "public_get", lambda *_args, **_kwargs: pytest.fail("archive file was fetched"))
    checkpoint, = hites.ADAPTER.fetch(JHAJJAR).followups
    with pytest.raises(FetchError) as deferred:
        hites.ADAPTER.fetch(checkpoint)
    assert deferred.value.error_code == hites_archive.RELATED_HOST_REVIEW


@pytest.fixture
def parsed_archive(official_archive, monkeypatch):
    _, raw, bids, terms = official_archive
    monkeypatch.setattr(hites_archive, "inspect_archive", partial(hites_archive.inspect_archive,
                                                                retrieve_reviewed_attachment=terms.__getitem__))
    checkpoint, = hites.ADAPTER.fetch(JHAJJAR).followups
    return hites.ADAPTER.fetch(checkpoint), raw, bids


def test_hites_archive_assigns_exact_bid_chronology(parsed_archive):
    result, _, _ = parsed_archive
    assert len(result.data) == 17
    assert result.data[0]["kind"] == "historical_archive"
    lots = {lot["reference"]: lot["historical_evidence"] for lot in result.data[1:]}
    assert set(lots) == set(REFERENCES)
    first, second, third = [lots[reference] for reference in REFERENCES[:3]]
    assert first["effective_deadline"] == "2023-08-04T15:00:00+05:30"
    assert second["disposition"] == "historical_cancelled" and second["effective_deadline"] is None
    assert third["effective_deadline"] == third["original_deadline"]
    assert len(first["chronology"]) == 1 and len(first["technical_amendments"]) == 1
    assert third["technical_amendments"] == []
    assert first["delivery"]["region"] == "haryana" and first["delivery"]["quantity"] == 1
    assert first["pdf_consignee"]["address"].endswith("New Delhi")


def test_hites_archive_retains_original_bytes(parsed_archive, test_schema, monkeypatch, tmp_path):
    result, raw, bids = parsed_archive
    monkeypatch.setenv("CRITICALCARE_RUNTIME_DIR", str(tmp_path))
    migrate()
    parent_key = stable_hash("hites", hites_archive.PARENT_ID)
    with scans.transaction() as connection:
        connection.execute("INSERT INTO sources (key,name,url) VALUES ('hites','HITES',%s)", (hites.ARCHIVE_URL,))
        (parent_id,) = connection.execute("""
            INSERT INTO tenders (identity_namespace,official_id,title,source_key,url)
            VALUES (%s,%s,'Historical publication','hites',%s) RETURNING id
        """, (f"hites:{parent_key}", parent_key[:16], hites.ARCHIVE_URL)).fetchone()
    first = result.data[1]["historical_evidence"]
    for _ in range(2):
        with scans.transaction() as connection:
            assert hites.ADAPTER.persist(connection, result).tender_ids == []
    archive_url = "https://api.hllhites.com/data/HITES/tenders/_4469.zip"
    with scans.transaction(snapshot=True) as connection:
        assert connection.execute("SELECT id FROM tenders").fetchall() == [(parent_id,)]
        assert connection.execute("SELECT COUNT(*) FROM tender_items").fetchone() == (0,)
        assert connection.execute("SELECT COUNT(*) FROM source_observations").fetchone() == (17,)
        assert connection.execute("SELECT COUNT(*) FROM tender_documents").fetchone() == (2,)
        count, = connection.execute("SELECT COUNT(*) FROM document_files").fetchone()
        assert count == len({original.digest for original in result.review.originals})
    assert read_protected_original(first["original"]["sha256"]) == bids[first["original"]["name"]]
    assert read_protected_original(first["original"]["archive_sha256"]) == raw[archive_url]
