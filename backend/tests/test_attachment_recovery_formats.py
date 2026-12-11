from io import BytesIO
from zipfile import ZipFile

import pytest

from critical_app.attachment_access import docx_findings, reviewed_buyer_file
from critical_app.attachments import extract_linked_document


def test_reviewed_buyer_formats_do_not_widen_hosts_or_other_folders():
    url = "https://fulfilment.gem.gov.in/contract/slafds?fileDownloadPath=SLA_UPLOAD_PATH/2026/Nov/GEM_2026_B_8306528/CLM0010/item@buyer.docx"
    assert reviewed_buyer_file(url) == ("GEM/2026/B/8306528", "docx")
    assert reviewed_buyer_file(url.replace("CLM0010", "CL10360").replace("docx", "pdf")) == ("GEM/2026/B/8306528", "pdf")
    assert reviewed_buyer_file(url.replace("CLM0010", "CL00001")) is None
    assert reviewed_buyer_file(url.replace(".docx", ".doc")) is None
    assert reviewed_buyer_file(url.replace("fulfilment.gem.gov.in", "foo.invalid")) is None
    assert reviewed_buyer_file(url + "&extra=value") is None


def word_bytes(*, macro=False):
    blob = BytesIO()
    with ZipFile(blob, "w") as archive:
        archive.writestr("word/document.xml", '<w:document xmlns:w="http://schemas.openxmlformats.org/wordprocessingml/2006/main">'
                         '<w:body><w:p><w:r><w:t>Bid Number: GEM/2026/B/8306528</w:t></w:r></w:p></w:body></w:document>')
        if macro:
            archive.writestr("word/vbaProject.bin", b"example")
    return blob.getvalue()


def test_word_extraction_reads_only_passive_text():
    report = docx_findings(word_bytes())
    assert report["fields"]["bid_reference"]["value"] == "GEM/2026/B/8306528"
    with pytest.raises(ValueError, match="macro"):
        docx_findings(word_bytes(macro=True))


def test_new_boq_purchase_variants_do_not_promote_simulators_or_services():
    blob = b"Item Title,Item Quantity\nHigh Frequency Oscillatory Neonatal Ventilator,1\nPatient Monitor Simulator Machine,5\nCMC for Sixth year,1\n"
    result = extract_linked_document(blob, {"role": "boq_line_items", "kind": "csv"})
    assert [(x["category"], x["quantity"]) for x in result["items"]] == [("VENTILATORS", 1)]
