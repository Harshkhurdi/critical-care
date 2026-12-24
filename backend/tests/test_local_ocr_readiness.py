import pymupdf

from critical_app import attachment_ocr
from critical_app.readiness import ocr_readiness
from tests.test_attachment_ocr import sample_pdf


def test_ocr_readiness_reports_languages_from_the_same_directory(tmp_path, monkeypatch):
    override = tmp_path / "override"
    runtime = tmp_path / "runtime"
    tessdata = runtime / "tessdata"
    override.mkdir()
    tessdata.mkdir(parents=True)
    (override / "hin.traineddata").write_bytes(b"language fixture")
    (tessdata / "eng.traineddata").write_bytes(b"language fixture")
    monkeypatch.setenv("TESSDATA_PREFIX", str(override))
    monkeypatch.setenv("CRITICALCARE_RUNTIME_DIR", str(runtime))

    assert attachment_ocr.local_language_data() == (str(tessdata), ("eng",))
    assert ocr_readiness().status == "ready"
    assert "Hindi data is unavailable" in ocr_readiness().detail

    (tessdata / "hin.traineddata").write_bytes(b"language fixture")
    assert attachment_ocr.local_language_data() == (str(tessdata), ("eng", "hin"))
    assert ocr_readiness().status == "warning"
    monkeypatch.setattr(attachment_ocr, "bilingual_ocr_ready", lambda: True)
    assert ocr_readiness().detail == "English and Hindi OCR language data are installed."


def test_recovery_preserves_page_diagnostics_if_ocr_cannot_load_data(tmp_path, monkeypatch):
    (tmp_path / "eng.traineddata").write_bytes(b"invalid traineddata")
    monkeypatch.setenv("TESSDATA_PREFIX", str(tmp_path))

    result = attachment_ocr.recover_attachment_pdf(sample_pdf("scan"))

    page, = result["pages"]
    assert result["needs_ocr"]
    assert page["status"] == "unread"
    assert page["reason"] == "local_pdf_extraction_error"
    assert page["error_type"] == "FzErrorLibrary"


def test_bilingual_readiness_probes_each_model_and_rechecks_after_replacement(tmp_path, monkeypatch):
    (tmp_path / "eng.traineddata").write_bytes(b"English fixture")
    hindi = tmp_path / "hin.traineddata"
    hindi.write_bytes(b"invalid Hindi fixture")
    monkeypatch.setenv("TESSDATA_PREFIX", str(tmp_path))
    attempts = []

    def probe(_pixmap, *, language, tessdata):
        attempts.append((tessdata, language))
        if language == "hin" and hindi.read_bytes().startswith(b"invalid"):
            raise RuntimeError("local model did not load")

    monkeypatch.setattr(pymupdf.Pixmap, "pdfocr_tobytes", probe)
    assert not attachment_ocr.bilingual_ocr_ready()
    assert not attachment_ocr.bilingual_ocr_ready()
    assert attempts == [(str(tmp_path), "eng"), (str(tmp_path), "hin")]
    hindi.write_bytes(b"Hindi model replaced")
    assert attachment_ocr.bilingual_ocr_ready()
    assert attempts == [(str(tmp_path), "eng"), (str(tmp_path), "hin")] * 2
