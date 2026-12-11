"""Check the whole original before treating a simple amendment as fully reviewed."""
import re

import pymupdf

from critical_app.document_extract import FIELD_LABELS, MAX_PAGES, MAX_TEXT, PDF_EXTRACTION_LOCK, VisibleHTML


SIMPLE_FIELDS = ("bid_reference", "amendment_date", "publication_date", "revised_deadline",
                 "revised_opening", "bid_opening", "declared_status")
HEADINGS = {"corrigendum", "amendment", "bid corrigendum", "corrigendum details",
            "all other terms and conditions remain unchanged."}


def unreviewed_line(content, fields):
    lines = [" ".join(line.split()) for line in content.splitlines() if line.strip()]
    index = 0
    while index < len(lines):
        line = lines[index]
        index += 1
        if line.casefold() in HEADINGS or re.fullmatch(r"(?:Page )?[1-9][0-9]*\s*(?:/|of)\s*[1-9][0-9]*", line, re.I):
            continue
        for key in SIMPLE_FIELDS:
            match = FIELD_LABELS[key].fullmatch(line)
            if key not in fields or not match:
                continue
            value = fields[key]["value"]
            if key == "declared_status" and value.casefold() not in {"closed", "cancelled", "canceled", "withdrawn"}:
                return line
            if match[1] and match[1].casefold() == value.casefold():
                break
            if not match[1] and index < len(lines) and lines[index].casefold() == value.casefold():
                index += 1
                break
        else:
            return line
    return None


def additional_terms(blob, kind, fields):
    if kind in {"html", "htm"}:
        content = blob.decode("utf-8-sig")
        if len(content) > MAX_TEXT or re.search(r"<(?:a|img|object|embed|iframe|svg|canvas|script|input|form)\b", content, re.I):
            return "HTML notice", "The amendment contains a link, visual content, or an unreviewed layout."
        parser = VisibleHTML()
        parser.feed(content)
        parser.close()
        extra = unreviewed_line("".join(parser.parts), fields)
        return ("HTML notice", extra) if extra else None
    if kind != "pdf":
        return "Official amendment", "The full amendment layout requires review."
    try:
        with PDF_EXTRACTION_LOCK, pymupdf.open(stream=blob, filetype="pdf") as doc:
            if doc.needs_pass or doc.embfile_count() or len(doc) > MAX_PAGES:
                return "Official PDF", "The complete amendment and its embedded contents require review."
            remaining = MAX_TEXT
            for page in doc:
                where = f"Page {page.number + 1}"
                if page.annot_xrefs() or page.get_image_info():
                    return where, "The amendment has linked, annotated, or image content requiring review."
                content = page.get_text()
                remaining -= len(content)
                if remaining < 0 or not content.strip():
                    return where, "The complete amendment text could not be checked."
                extra = unreviewed_line(content, fields)
                if extra:
                    return where, extra
    except (RuntimeError, ValueError):
        return "Official PDF", "The complete amendment layout could not be verified."
    return None
