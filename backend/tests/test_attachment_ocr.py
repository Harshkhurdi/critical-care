import pymupdf

from critical_app import attachment_ocr


def sample_pdf(*pages):
    with pymupdf.open() as pdf:
        for content in pages:
            page = pdf.new_page()
            if content == "scan":
                page.draw_rect(pymupdf.Rect(20, 20, 300, 90), fill=(0.4, 0.4, 0.4))
            elif content:
                page.insert_text((40, 50), content)
        return pdf.tobytes()


def fake_ocr(monkeypatch, languages=("eng", "hin")):
    attempted = []
    ocr_layer = object()
    get_text = pymupdf.Page.get_text

    def read_ocr(page, **options):
        attempted.append((page.number + 1, options["language"]))
        return ocr_layer

    def read_text(page, *args, **kwargs):
        if kwargs.get("textpage") is ocr_layer:
            return "Bid Number: GEM/2026/B/9876543\nItem Category: Syringe Pump\n"
        return get_text(page, *args, **kwargs)

    monkeypatch.setattr(attachment_ocr, "local_language_data", lambda: ("/fake/tessdata", languages))
    monkeypatch.setattr(pymupdf.Page, "get_textpage_ocr", read_ocr)
    monkeypatch.setattr(pymupdf.Page, "get_text", read_text)
    return attempted


def test_ocr_resumes_unread_pages_without_reprocessing_completed_pages(monkeypatch):
    blob = sample_pdf("Readable text from the original purchase notice", "scan", "scan", "")
    attempted = fake_ocr(monkeypatch)
    checkpoints = {}

    def save(record):
        checkpoints[record["page_number"]] = record

    first = attachment_ocr.recover_attachment_pdf(blob, save_checkpoint=save, ocr_budget=1)
    assert [page["status"] for page in first["pages"]] == ["native_text", "ocr", "deferred", "blank"]
    assert first["needs_ocr"] and not first["complete"]
    assert set(checkpoints) == {1, 2, 4}
    second = attachment_ocr.recover_attachment_pdf(blob, checkpoints=checkpoints, save_checkpoint=save, ocr_budget=1)

    assert attempted == [(2, "eng+hin"), (3, "eng+hin")]
    assert second["complete"] and not second["needs_ocr"]
    assert set(checkpoints) == {1, 2, 3, 4}
    assert second["findings"]["fields"] == {}
    assert second["findings"]["items"] == []
    assert second["findings"]["ocr_review"]["items"][0]["location"] == "Page 2"
    assert second["findings"]["ocr_review"]["recognized_references"] == [
        {"value": "GEM/2026/B/9876543", "location": "Page 2"},
        {"value": "GEM/2026/B/9876543", "location": "Page 3"},
    ]


def test_preserves_phase_six_evidence_and_reuses_previously_read_pages(monkeypatch):
    attempted = fake_ocr(monkeypatch, languages=("eng",))
    previous = {
        "parser_version": "official-layout-8",
        "notes": ["OCR failed on page 3.", "Page 3 has very little extractable text.",
                  "Page 5 has very little extractable text.", "Conflicting values for buyer_name in the same document."],
        "fields": {"bid_reference": {"value": "GEM/2026/B/7654321", "location": "Page 2"}},
    }
    result = attachment_ocr.recover_attachment_pdf(sample_pdf(*["scan"] * 5), previous_findings=previous)
    assert attempted == [(3, "eng"), (5, "eng")]
    assert [page["status"] for page in result["pages"]] == ["previous_ocr", "previous_ocr", "ocr", "previous_ocr", "ocr"]
    assert result["findings"]["fields"] == previous["fields"]
    assert result["findings"]["notes"] == [previous["notes"][-1]]
    assert result["findings"]["ocr_review"]["fields"]["bid_reference"]["value"] == "GEM/2026/B/9876543"


def test_unavailable_language_keeps_scan_unread(monkeypatch):
    attempted = fake_ocr(monkeypatch, languages=())
    result = attachment_ocr.recover_attachment_pdf(sample_pdf("scan"))
    assert attempted == []
    assert result["complete"] and result["needs_ocr"]
    assert result["pages"][0]["reason"] == "ocr_language_data_unavailable"


def test_space_pause_preserves_progress_without_marking_pending_pages_complete(monkeypatch):
    attempted = fake_ocr(monkeypatch)
    saved = []
    result = attachment_ocr.recover_attachment_pdf(
        sample_pdf("", "scan"), allow_ocr=False, save_checkpoint=saved.append,
    )
    assert attempted == []
    assert [page["status"] for page in saved] == ["blank"]
    assert not result["complete"]
    assert result["pages"][1]["status"] == "deferred"


def test_page_cap_keeps_uninspected_content_visible(monkeypatch):
    monkeypatch.setattr(attachment_ocr, "MAX_PAGES", 2)
    result = attachment_ocr.recover_attachment_pdf(sample_pdf("", "", "scan"), ocr_budget=2)
    assert result["complete"] and result["needs_ocr"]
    assert result["page_count"] == 3
    assert result["page_limit"] == len(result["pages"]) == 2


def test_sectioned_ocr_runs_only_after_full_page_is_unread(monkeypatch):
    rotations = []
    get_text = pymupdf.Page.get_text
    ocr_layer = object()

    def read_text(page, *args, **kwargs):
        if kwargs.get("textpage") is ocr_layer:
            return ""
        return get_text(page, *args, **kwargs)

    def read_region(page, box, rotation, dpi, language, language_path):
        rotations.append(rotation)
        if rotation == 270:
            return "Item Title: Patient Monitor Simulator Machine"
        return ""

    monkeypatch.setattr(attachment_ocr, "local_language_data", lambda: ("/fake/tessdata", ("eng",)))
    monkeypatch.setattr(pymupdf.Page, "get_textpage_ocr", lambda page, **options: ocr_layer)
    monkeypatch.setattr(pymupdf.Page, "get_text", read_text)
    monkeypatch.setattr(attachment_ocr, "read_rendered_region", read_region)
    result = attachment_ocr.recover_attachment_pdf(sample_pdf("scan"))
    assert rotations == [0, 0, 270, 270]
    assert result["complete"] and not result["needs_ocr"]
    page = result["pages"][0]
    assert (page["status"], page["reason"], page["ocr_rotation"]) == ("ocr", "readable_sectioned_raster_text", 270)
    assert result["findings"]["ocr_review"]["items"] == []


def raster_pdf(width=595, height=842):
    image = pymupdf.Pixmap(pymupdf.csRGB, pymupdf.IRect(0, 0, 32, 48), False)
    image.clear_with(255)
    with pymupdf.open() as pdf:
        page = pdf.new_page(width=width, height=height)
        page.insert_image(page.rect, pixmap=image)
        return pdf.tobytes()


def test_large_scan_uses_bounded_image_resolution_and_keeps_ocr_as_review(monkeypatch):
    renders = []

    def read_image(image, dpi, language, language_path):
        renders.append((image.width * image.height, dpi, language))
        return "TECHNICAL SPECIFICATIONS FOR MULTIPARA MONITOR\nType of equipment: Multiparameter bedside patient monitor"

    monkeypatch.setattr(attachment_ocr, "local_language_data", lambda: ("/fake/tessdata", ("eng",)))
    monkeypatch.setattr(attachment_ocr, "read_ocr_image", read_image)
    previous = {1: {"page_number": 1, "status": "unread", "reason": "render_size_limit"}}
    result = attachment_ocr.recover_attachment_pdf(
        raster_pdf(1765, 2575), previous_checkpoints=previous,
        previous_findings={"notes": [attachment_ocr.UNREAD_PAGE_NOTE, "No readable notice text was found."], "items": []},
    )

    page = result["pages"][0]
    assert page["reason"] == "readable_bounded_raster_text"
    assert page["render_dpi"] < 100
    assert 3_000_000 < renders[0][0] <= attachment_ocr.MAX_RENDER_PIXELS
    assert renders[0][1:] == (180, "eng")
    assert result["pages_ocr_attempted"] == 1 and not result["needs_ocr"]
    assert result["findings"]["items"] == result["findings"]["ocr_review"]["items"] == []
    assert result["findings"]["notes"] == []


def test_near_blank_scan_preserves_review_and_does_not_repeat_matching_failed_profile(monkeypatch):
    attempted = fake_ocr(monkeypatch, languages=("eng",))
    contrast = []
    saved = []

    def read_image(image, dpi, language, language_path):
        contrast.append((image.width, image.height, dpi, language))
        return "A long line that was mistakenly recognized from an almost white image."

    monkeypatch.setattr(attachment_ocr, "read_ocr_image", read_image)
    earlier_unread = {
        "page_number": 1, "status": "unread", "reason": "ocr_text_below_threshold", "ocr_dpi": 180, "ocr_language": "eng",
    }
    first = attachment_ocr.recover_attachment_pdf(
        raster_pdf(), previous_checkpoints={1: earlier_unread}, save_checkpoint=saved.append,
    )

    assert attempted == []
    [(width, height, dpi, language)] = contrast
    assert width < 595 * 2.5 and height < 842 * 2.5
    assert (dpi, language) == (180, "eng")
    assert first["needs_ocr"] and first["complete"]
    assert first["pages"][0]["reason"] == "near_blank_scan_no_readable_text"
    assert first["pages"][0]["text"] == ""
    assert saved == first["pages"]


def test_legacy_successes_are_reused_and_current_checkpoints_take_precedence(monkeypatch):
    attempted = fake_ocr(monkeypatch)
    older = attachment_ocr.recover_attachment_pdf(sample_pdf("scan", "Old read at page two", ""))
    attempted.clear()
    current_page = {**older["pages"][1], "text": "Replacement current checkpoint at page two"}
    saved = []
    result = attachment_ocr.recover_attachment_pdf(
        sample_pdf("scan", "Old read at page two", ""),
        checkpoints={2: current_page}, previous_checkpoints={page["page_number"]: page for page in older["pages"]},
        save_checkpoint=saved.append,
    )

    assert result["pages"] == [older["pages"][0], current_page, older["pages"][2]]
    assert attempted == saved == []
    assert result["pages_ocr_attempted"] == 0 and not result["needs_ocr"]


def test_bilingual_recovery_retries_unread_english_pages_and_retains_successes(monkeypatch):
    attempted = fake_ocr(monkeypatch)
    monkeypatch.setattr(attachment_ocr, "bilingual_ocr_ready", lambda: True)
    original = {"items": [{"description": "Existing native finding"}], "fields": {"bid_reference": {"value": "NIT/12"}}}
    pdf = sample_pdf("scan", "scan")
    old = attachment_ocr.recover_attachment_pdf(pdf, ocr_budget=1)["pages"][0]
    attempted.clear()
    saved = []
    result = attachment_ocr.recover_attachment_pdf(
        pdf, previous_findings=original, require_bilingual=True, ocr_budget=1, save_checkpoint=saved.append,
        previous_checkpoints={1: old, 2: {"status": "unread", "reason": "ocr_text_below_threshold",
                                         "ocr_language": "eng", "ocr_dpi": 180}},
    )
    assert result["complete"] and not result["needs_ocr"]
    assert result["pages"][0] == old
    assert [entry["page_number"] for entry in saved] == [2]
    assert attempted == [(2, "eng+hin")]
    assert result["findings"]["ocr_recovery_version"] == attachment_ocr.BILINGUAL_OCR_RECOVERY_VERSION
    assert result["findings"]["items"] == original["items"]
    assert result["findings"]["fields"] == original["fields"]


def test_bilingual_recovery_with_a_missing_model_stays_resumable(monkeypatch):
    attempted = fake_ocr(monkeypatch, languages=("eng",))
    result = attachment_ocr.recover_attachment_pdf(sample_pdf("scan"), require_bilingual=True)
    assert result["resumable"] and result["needs_ocr"]
    assert result["pages"][0]["reason"] == "ocr_language_data_unavailable"
    assert attempted == []


def test_bilingual_recovery_never_counts_a_textless_old_marker_as_readable(monkeypatch):
    old_marker = {"page_number": 1, "status": "previous_ocr", "reason": "earlier_successful_ocr"}
    old_review = {"fields": {"bid_reference": {"value": "GEM/2026/B/1234", "location": "Page 1"}}}
    options = {"previous_checkpoints": {1: old_marker}, "previous_findings": {"ocr_review": old_review},
               "require_bilingual": True}
    attempted = fake_ocr(monkeypatch)
    monkeypatch.setattr(attachment_ocr, "bilingual_ocr_ready", lambda: True)
    blob = sample_pdf("scan")
    deferred = attachment_ocr.recover_attachment_pdf(blob, ocr_budget=0, **options)
    assert deferred["pages"][0]["status"] == "deferred" and deferred["resumable"]
    assert deferred["findings"]["ocr_review"] == old_review
    assert attempted == []

    result = attachment_ocr.recover_attachment_pdf(blob, **options)
    assert attempted == [(1, "eng+hin")]
    assert result["pages"][0]["status"] == "ocr" and not result["needs_ocr"]
    assert result["findings"]["prior_ocr_review"] == old_review
    assert result["findings"]["ocr_review"]["fields"]["bid_reference"]["value"] == "GEM/2026/B/9876543"


def test_hindi_vowel_marks_count_only_when_attached_to_hindi_letters():
    assert attachment_ocr.text_is_readable("की की की की की की की की की की")
    assert not attachment_ocr.text_is_readable("ािुेोािुेोािुेो abcdefghij")
