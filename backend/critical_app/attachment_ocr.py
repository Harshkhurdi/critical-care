"""Page checkpoints for recovering text from protected attachment PDFs."""

from collections.abc import Callable, Mapping
from functools import lru_cache
from itertools import islice
from math import ceil
import os
from pathlib import Path
import re
from time import monotonic

import pymupdf

from critical_app.document_extract import (
    GEM_REFERENCE,
    LAYOUT_SIGNAL,
    MAX_DOCUMENT_BYTES,
    MAX_PAGES,
    MAX_TEXT,
    PDF_EXTRACTION_LOCK,
    PARSER_VERSION,
    extract_sections,
    pdf_layout,
)
from critical_app.processing_metrics import measure


ARCHIVED_OCR_RECOVERY_VERSION = "attachment-pdf-ocr-1"
PREVIOUS_OCR_RECOVERY_VERSION = "attachment-pdf-ocr-2"
OCR_RECOVERY_VERSION = "attachment-pdf-ocr-3"
BILINGUAL_OCR_RECOVERY_VERSION = "attachment-pdf-ocr-bilingual-1"
OCR_CHECKPOINT_VERSIONS = (ARCHIVED_OCR_RECOVERY_VERSION, PREVIOUS_OCR_RECOVERY_VERSION,
                           OCR_RECOVERY_VERSION, BILINGUAL_OCR_RECOVERY_VERSION)
LEGACY_LAYOUTS = {"official-layout-8", "official-layout-9", "official-layout-10", "official-layout-11"}
READ_PAGE_STATUSES = {"blank", "native_text", "ocr", "previous_ocr"}
PAGE_TEXT_LIMIT = 16_000
MAX_RENDER_PIXELS = 4_000_000
MAX_OCR_SECONDS = 25
RASTER_OCR_DPI = 180
MIN_RASTER_EDGE = 640
NEAR_BLANK_INK_FRACTION = 0.0001
SCAN_CONTRAST = bytes(max(0, min(255, 255 - (250 - shade) * 5)) for shade in range(256))
SCAN_DARK_PIXELS = bytes(int(shade < 128) for shade in range(256))
UNREAD_PAGE_NOTE = "Page recovery found unread content. Check the page diagnostics."
OLD_OCR_NOTE = re.compile(
    r"(?:Page (\d+) has very little extractable text\.|OCR (?:failed|was paused for low disk space) on page (\d+)\.)"
)
PROCUREMENT_WORDS = re.compile(
    r"\b(?:bid|boq|buyer|consignee|delivery|financial|item|number|procurement|quantity|tender|technical|warranty)\b",
    re.I,
)
DEVANAGARI_MARKS = re.compile(r"[ऄ-हक़-ॡ]([\u0900-\u0903\u093a-\u094f\u0951-\u0957\u0962-\u0963]+)")


def local_language_data() -> tuple[str | None, tuple[str, ...]]:
    """Select installed language files that can be opened by one OCR invocation."""
    runtime = Path(os.environ.get("CRITICALCARE_RUNTIME_DIR") or Path(__file__).resolve().parents[2] / ".runtime")
    folders = (
        os.environ.get("TESSDATA_PREFIX"),
        runtime / "tessdata",
        "/opt/homebrew/share/tessdata",
        "/usr/local/share/tessdata",
    )
    hindi_only = (None, ())
    for folder in filter(None, folders):
        path = Path(folder)
        languages = []
        for name in ("eng", "hin"):
            data = path / f"{name}.traineddata"
            try:
                if data.is_file() and data.stat().st_size:
                    with data.open("rb") as stream:
                        if stream.read(1):
                            languages.append(name)
            except OSError:
                continue
        if "eng" in languages:
            return str(path), tuple(languages)
        if languages and hindi_only[0] is None:
            hindi_only = (str(path), tuple(languages))
    return hindi_only


@lru_cache(maxsize=4)
def _ocr_models_load(path, model_versions):
    # Verify each model separately. Tesseract can start a combined session
    # when just one of the requested models loads.
    try:
        with PDF_EXTRACTION_LOCK:
            probe = pymupdf.Pixmap(pymupdf.csRGB, pymupdf.IRect(0, 0, 64, 64), False)
            probe.clear_with(255)
            for language, _ in model_versions:
                probe.pdfocr_tobytes(language=language, tessdata=path)
    except (RuntimeError, ValueError, pymupdf.mupdf.FzErrorLibrary):
        return False
    return True


def bilingual_ocr_ready():
    path, languages = local_language_data()
    if path is None or languages != ("eng", "hin"):
        return False
    try:
        stats = [(Path(path) / f"{name}.traineddata").stat() for name in languages]
    except OSError:
        return False
    versions = tuple((name, (stat.st_dev, stat.st_ino, stat.st_size, stat.st_mtime_ns, stat.st_ctime_ns))
                     for name, stat in zip(languages, stats))
    return _ocr_models_load(path, versions)


def text_is_readable(value, *, minimum=20):
    letters = sum(character.isalpha() or character.isdecimal() for character in value)
    visible = sum(not character.isspace() for character in value)
    marks = sum(len(match[1]) for match in DEVANAGARI_MARKS.finditer(value))
    return len(value.strip()) >= minimum and letters >= 10 and letters + marks >= visible * 0.55


def earlier_ocr_pages(previous):
    """The old extractor only OCR-read the first four textless pages."""
    if previous.get("parser_version") not in LEGACY_LAYOUTS:
        return set()
    notes = previous.get("notes", [])
    incomplete = {int(match[1] or match[2]) for note in notes if (match := OLD_OCR_NOTE.fullmatch(note))}
    if not incomplete or "Extraction pending." in notes:
        return set()
    # Page-specific errors were emitted in page order and the database kept only
    # the first 12 notes. An incomplete page after page 4 confirms the earlier
    # pages were visited. With fewer than 12 notes, all page errors survived.
    if len(notes) == 12 and max(incomplete) <= 4:
        return set()
    return set(range(1, 5)) - incomplete


def page_geometry(page):
    images = page.get_image_info()
    page_box = page.rect * page.derotation_matrix
    area = page_box.get_area()
    coverage = [
        pymupdf.Rect(image["bbox"]).intersect(page_box).get_area() / area
        for image in images
    ] if area > 0 else []
    return {
        "image_count": len(images),
        "largest_image_fraction": round(max(coverage, default=0), 3),
        # Overlapping image rectangles can add to more than the page area.
        "raster_fraction_estimate": round(min(1, sum(coverage)), 3),
        "rotation": page.rotation,
    }


def render_dpi(page):
    area = page.rect.get_area()
    if area <= 0:
        return 0
    dpi = min(RASTER_OCR_DPI, int(72 * (MAX_RENDER_PIXELS / area) ** 0.5))
    if ceil(page.rect.width * dpi / 72) * ceil(page.rect.height * dpi / 72) > MAX_RENDER_PIXELS:
        dpi -= 1
    return dpi


def blank_page(page):
    # A scan which cannot be read can still contain a faint stamp or handwriting.
    # Only a white render on a page with no visible image is treated as blank.
    preview = page.get_pixmap(matrix=pymupdf.Matrix(1, 1), colorspace=pymupdf.csGRAY, annots=True)
    return min(preview.samples, default=0) >= 254


def page_evidence(page, text_page, value, location, used_ocr):
    notes = []
    fields, destinations = [], []
    if LAYOUT_SIGNAL.search(value):
        try:
            fields, destinations, _ = pdf_layout(page, text_page, location, used_ocr)
        except (RuntimeError, ValueError) as exc:
            notes.append(f"Table geometry could not be read on {location.lower()} ({type(exc).__name__}).")
    return {"layout_fields": fields, "layout_destinations": destinations, "notes": notes}


def page_text(record, page, text_page, value, status, reason):
    record.update(
        status=status, reason=reason, text=value[:PAGE_TEXT_LIMIT],
        extracted_characters=len(value.strip()), text_truncated=len(value) > PAGE_TEXT_LIMIT,
    )
    record.update(page_evidence(page, text_page, record["text"], f"Page {record['page_number']}", status == "ocr"))
    return record


def read_ocr_image(image, dpi, language, language_path):
    image.set_dpi(dpi, dpi)
    with measure("ocr"):
        recognized = image.pdfocr_tobytes(compress=False, language=language, tessdata=language_path)
    with pymupdf.open(stream=recognized, filetype="pdf") as text_pdf:
        return text_pdf[0].get_text(sort=True)


def read_rendered_region(page, box, rotation, dpi, language, language_path):
    zoom = dpi / 72
    image = page.get_pixmap(
        matrix=pymupdf.Matrix(zoom, zoom).prerotate(rotation), clip=box,
        colorspace=pymupdf.csRGB, annots=False,
    )
    return read_ocr_image(image, dpi, language, language_path)


def contrast_ocr(page, dpi, language, language_path):
    """Read a contrast-stretched scan after trimming common scanner-edge bands."""
    margin = 0.025
    width, height = page.rect.width, page.rect.height
    interior = pymupdf.Rect(width * margin, height * margin, width * (1 - margin), height * (1 - margin))
    zoom = dpi / 72
    gray = page.get_pixmap(matrix=pymupdf.Matrix(zoom, zoom), clip=interior, colorspace=pymupdf.csGRAY, annots=True)
    enhanced = gray.samples.translate(SCAN_CONTRAST)
    ink_fraction = enhanced.translate(SCAN_DARK_PIXELS).count(b"\x01") / len(enhanced)
    image = pymupdf.Pixmap(pymupdf.csGRAY, gray.width, gray.height, enhanced, False)
    value = read_ocr_image(pymupdf.Pixmap(pymupdf.csRGB, image), dpi, language, language_path)
    return value, ink_fraction


def raster_page_text(record, value, reason):
    return {
        **record, "status": "ocr", "reason": reason, "text": value[:PAGE_TEXT_LIMIT],
        "extracted_characters": len(value.strip()), "text_truncated": len(value) > PAGE_TEXT_LIMIT,
        "layout_fields": [], "layout_destinations": [],
        "notes": [f"Raster OCR recovered text on page {record['page_number']}. Check the original for table geometry."],
    }


def sectioned_ocr(page, dpi, language, language_path):
    """Suppress empty margins and break up unusual page layouts after full-page OCR fails."""
    width, height = page.rect.width, page.rect.height
    top_and_bottom = ((0, 0, width, height * 0.51), (0, height * 0.49, width, height))
    left_and_right = (
        (width * 0.09, height * 0.025, width * 0.52, height * 0.975),
        (width * 0.48, height * 0.025, width * 0.91, height * 0.975),
    )
    for rotation, regions in ((0, top_and_bottom), (270, left_and_right), (90, left_and_right)):
        parts = [
            read_rendered_region(page, pymupdf.Rect(region), rotation, dpi, language, language_path)
            for region in regions
        ]
        value = "\n".join(parts)
        if not text_is_readable(value):
            continue
        # Reject sideways OCR gibberish. English procurement labels or a Hindi
        # word demonstrate recognizable text before using a rotated attempt.
        if rotation and not (PROCUREMENT_WORDS.search(value) or re.search(r"[\u0900-\u097f]{5,}", value)):
            continue
        return value, rotation
    return "", None


def recover_page(page, index, prior_ocr, language_path, languages, ocr_allowed, previous_page):
    record = {"page_number": index, "native_characters": 0, "image_count": None}
    try:
        native_page = page.get_textpage()
        native_text = page.get_text(textpage=native_page)
        record["native_characters"] = len(native_text.strip())
        record.update(page_geometry(page))
        raster = record["raster_fraction_estimate"]
        if text_is_readable(native_text, minimum=120 if raster >= 0.30 else 20):
            return page_text(record, page, native_page, native_text, "native_text", "readable_text_layer")
        if (not previous_page and index in prior_ocr and len(native_text.strip()) < 20
                and max(page.rect.width, page.rect.height) <= 2000):
            return {**record, "status": "previous_ocr", "reason": "earlier_successful_ocr"}

        dpi = render_dpi(page)
        use_bounded_raster = dpi < 100
        if use_bounded_raster and (record["largest_image_fraction"] < 0.8
                                   or min(page.rect.width, page.rect.height) * dpi / 72 < MIN_RASTER_EDGE):
            return {**record, "status": "unread", "reason": "render_size_limit"}
        if not record["image_count"] and not native_text.strip() and blank_page(page):
            return {**record, "status": "blank", "reason": "white_render_without_images"}

        if not languages:
            return {**record, "status": "unread", "reason": "ocr_language_data_unavailable"}
        if not ocr_allowed:
            return {**record, "status": "deferred", "reason": "ocr_budget"}
        # Hindi text can share a page with English buyer labels and tender IDs.
        # Use both installed data sets for pages whose text layer is too sparse
        # to identify the language reliably.
        language = "+".join(languages)
        record.update(ocr_language=language, ocr_dpi=dpi)
        value = (previous_page or {}).get("text", "")
        reason = "ocr_text_below_threshold"
        previous_profile_failed = (previous_page and previous_page.get("status") == "unread"
                                   and previous_page.get("reason") == reason
                                   and previous_page.get("ocr_language") == language and previous_page.get("ocr_dpi") == dpi)
        if use_bounded_raster:
            # Some scans use one PDF point per pixel. Their paint dimensions
            # are not their effective scanner resolution or OCR image DPI.
            zoom = dpi / 72
            image = page.get_pixmap(matrix=pymupdf.Matrix(zoom, zoom), colorspace=pymupdf.csRGB, annots=True)
            record.update(render_dpi=dpi, ocr_dpi=RASTER_OCR_DPI, ocr_profile="bounded_raster")
            value = read_ocr_image(image, RASTER_OCR_DPI, language, language_path)
            if text_is_readable(value):
                return raster_page_text(record, value, "readable_bounded_raster_text")
        elif not previous_profile_failed:
            with measure("ocr"):
                ocr_page = page.get_textpage_ocr(tessdata=language_path, language=language, dpi=dpi, full=True)
            value = page.get_text(textpage=ocr_page)
            if text_is_readable(value):
                return page_text(record, page, ocr_page, value, "ocr", "readable_raster_text")
            sectioned, rotation = sectioned_ocr(page, dpi, language, language_path)
            if sectioned:
                return raster_page_text({**record, "ocr_rotation": rotation}, sectioned, "readable_sectioned_raster_text")

        if raster >= 0.30 and not use_bounded_raster:
            enhanced, ink_fraction = contrast_ocr(page, dpi, language, language_path)
            record.update(ocr_profile="contrast_trimmed_raster", interior_dark_fraction=round(ink_fraction, 7))
            if ink_fraction < NEAR_BLANK_INK_FRACTION and not native_text.strip():
                reason = "near_blank_scan_no_readable_text"
            elif text_is_readable(enhanced):
                return raster_page_text(record, enhanced, "readable_contrast_raster_text")

        return {
            **record, "status": "unread", "reason": reason,
            "text": value[:PAGE_TEXT_LIMIT], "extracted_characters": len(value.strip()),
        }
    except (RuntimeError, ValueError, OverflowError, pymupdf.mupdf.FzErrorLibrary) as exc:
        return {**record, "status": "unread", "reason": "local_pdf_extraction_error", "error_type": type(exc).__name__}


def summarize_text(pages):
    sections, notes, fields, destinations = [], [], {}, []
    remaining = MAX_TEXT
    references = []
    for record in pages:
        location = f"Page {record['page_number']}"
        value = record["text"]
        notes.extend(record.get("notes", []))
        if record["text_truncated"] or len(value) > remaining:
            notes.append(f"Text review was capped on {location.lower()}.")
        sections.append((location, value[:remaining]))
        if len(value) <= remaining:
            fields[location] = record["layout_fields"]
            destinations.extend(record["layout_destinations"])
            references.extend(
                {"value": reference, "location": location} for reference in sorted(set(GEM_REFERENCE.findall(value)))
            )
        remaining -= min(len(value), remaining)
        if remaining == 0:
            break
    return {
        **extract_sections(sections, notes, layout_fields=fields, layout_destinations=destinations),
        "recognized_references": references[:100],
    }


def recovered_findings(previous, records, *, needs_ocr, recovery_version):
    findings = {
        "items": [], "fields": {}, "field_excerpts": {}, "destinations": [],
        "parser_version": PARSER_VERSION, **previous,
    }
    ocr_records = [record for record in records if record["status"] == "ocr"]
    native_records = [record for record in records if record["status"] == "native_text"]
    if ocr_records:
        review = summarize_text(ocr_records)
        if (recovery_version == BILINGUAL_OCR_RECOVERY_VERSION
                and (earlier_review := previous.get("ocr_review")) and earlier_review != review):
            findings.setdefault("prior_ocr_review", earlier_review)
        findings["ocr_review"] = review
    if native_records and not previous:
        findings.update(summarize_text(native_records))
    notes = [note for note in findings.get("notes", []) if note != UNREAD_PAGE_NOTE and not OLD_OCR_NOTE.fullmatch(note)]
    if ocr_records or native_records:
        notes = [note for note in notes if not note.startswith("No readable notice text was found.")]
    if needs_ocr:
        notes.append(UNREAD_PAGE_NOTE)
    findings["notes"] = list(dict.fromkeys(notes))
    findings["ocr_recovery_version"] = recovery_version
    return findings


def recover_attachment_pdf(
    blob: bytes,
    *,
    previous_findings: Mapping | None = None,
    checkpoints: Mapping[int, dict] | None = None,
    previous_checkpoints: Mapping[int, dict] | None = None,
    save_checkpoint: Callable[[dict], None] | None = None,
    ocr_budget: int = 8,
    allow_ocr: bool = True,
    require_bilingual: bool = False,
):
    """Read missing pages and return bounded findings for the same PDF digest.

    Checkpoints belong to the protected SHA-256. The caller provides current
    and previous version rows separately and persists newly finalized pages.
    """
    if not blob.startswith(b"%PDF-") or len(blob) > MAX_DOCUMENT_BYTES:
        raise ValueError("Choose a supported PDF up to 16 MiB.")
    if not 0 <= ocr_budget <= MAX_PAGES:
        raise ValueError(f"Choose an OCR page budget from 0 to {MAX_PAGES}.")

    previous = previous_findings or {}
    prior_ocr = set() if require_bilingual else earlier_ocr_pages(previous)
    cached = checkpoints or {}
    legacy = previous_checkpoints or {}
    language_path, languages = local_language_data()
    recovery_version = BILINGUAL_OCR_RECOVERY_VERSION if require_bilingual else OCR_RECOVERY_VERSION
    if require_bilingual and not bilingual_ocr_ready():
        language_path, languages = None, ()
    start = monotonic()
    records = []
    attempted = 0

    with PDF_EXTRACTION_LOCK, pymupdf.open(stream=blob, filetype="pdf") as pdf:
        if pdf.needs_pass or not len(pdf):
            raise ValueError("The PDF is encrypted or contains no pages.")
        page_count = len(pdf)
        embedded_files = pdf.embfile_count()
        repaired = pdf.is_repaired
        for index, page in enumerate(islice(pdf, MAX_PAGES), 1):
            record = cached.get(index)
            previous_page = legacy.get(index)
            if record and record.get("reason") == "ocr_language_data_unavailable" and languages:
                # The operator may have installed the local language pack since
                # the last attempt. Successful page checkpoints are immutable.
                record = None
            if (not record and previous_page and previous_page["status"] in READ_PAGE_STATUSES
                    and not (require_bilingual and previous_page["status"] == "previous_ocr")):
                record = previous_page
            if not record:
                allowed = allow_ocr and attempted < ocr_budget and monotonic() - start < MAX_OCR_SECONDS
                record = recover_page(page, index, prior_ocr, language_path, languages, allowed, previous_page)
                if not allow_ocr and record["status"] == "deferred":
                    record["reason"] = "ocr_paused"
                if "ocr_language" in record:
                    attempted += 1
                if save_checkpoint and record["status"] != "deferred":
                    save_checkpoint(record)
            records.append(record)

    complete = all(record["status"] != "deferred" for record in records)
    needs_ocr = page_count > MAX_PAGES or any(record["status"] in {"unread", "deferred"} for record in records)
    return {
        "findings": recovered_findings(previous, records, needs_ocr=needs_ocr, recovery_version=recovery_version),
        "pages": records, "complete": complete, "needs_ocr": needs_ocr,
        "page_count": page_count, "page_limit": MAX_PAGES,
        "embedded_files": embedded_files, "repaired_pdf": repaired,
        "available_ocr_languages": list(languages),
        "pages_ocr_attempted": attempted,
        "resumable": not complete or any(record.get("reason") == "ocr_language_data_unavailable"
                                          for record in records),
    }
