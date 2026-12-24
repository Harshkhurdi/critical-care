"""Bounded local extraction. Equipment suggestions come from purchase-item fields."""

import csv
from dataclasses import asdict, dataclass
from datetime import datetime
import io
import os
import re
from threading import Lock
from html.parser import HTMLParser
from itertools import islice
from zipfile import ZipFile

import openpyxl
import pymupdf
import xlrd

from critical_app.amendment_documents import pdf_amendment, pdf_buyer_finalization
from critical_app.delivery_geography import classify_delivery
from critical_app.jkmscl_covers import cover_evidence, warehouse_delivery
from critical_app.processing_metrics import measure
from critical_app.reverse_auction import extract_reverse_auction

MAX_DOCUMENT_BYTES = 16 * 1024 * 1024
DOCUMENT_TYPES = {"pdf", "html", "htm", "csv", "xlsx", "xls"}
PARSER_VERSION = "official-layout-16"
MAX_TEXT = 160_000
MAX_ROWS = 2_000
MAX_WORKSHEETS = 12
MAX_COLUMNS = 24
MAX_SHEET_ITEMS = 100
MAX_PAGES = 100
PDF_EXTRACTION_LOCK = Lock()
CATEGORIES = {
    "VENTILATORS": (
        r"(?:(?:icu|neonatal(?: transport)?|portable|transport|adult|paediatric|pediatric) )?ventilators?"
        r"|neonatal ventilators? with nippv"
        r"|high frequency oscillatory neonatal ventilator"
        r"|icu ventilator with automatic closed[ -]loop weaning with (?:proportional assist ventilation )?pav"
    ),
    "DEFIBRILLATORS": (
        r"(?:automated|automatic) external defibrillators?(?: \(aeds?\))?|aeds?"
        r"|(?:(?:cardiac|biphasic|manual|external|automated|automatic) )?defibrillators?"
        r"(?: with (?:a |integrated )?(?:(?:ecg|cardiac|patient) )?monitors?"
        r"| with (?:tc |transcutaneous )?pacing(?: mode)?| with cpr monitoring and tc pacing"
        r"| with external pacers?| with recorder and monitor)?"
        r"|cardiac monitors? with defibrillators?|cardiac monitoring with biphasic defibrillators?"
        r"|philips heart ?start hs1 aed|defibrilator"
    ),
    "PATIENT_MONITORS": (
        r"(?:(?:(?:high|low)[ -]end|neonatal) )?(?:multi[ -]?(?:parameter|para) (?:patient |bedside |vital signs )?"
        r"|(?:transport|invasive|bedside|icu) patient |(?:patient|bedside|icu) )monitors?"
        r"(?:\s*-\s*(?:high|low)[ -]end)?"
        r"(?: with (?:central monitoring (?:station|system)|(?:invasive|non[ -]?invasive) (?:blood pressure|monitoring)))?"
        r"|dr diaz multi parameters pm12 12 point 1 inch patient monitor"
        r"|multipara monitor(?: with stand| high end)?|mulitpara monitor with stand|multipara patient monitor le1"
        r"|(?:high[ -]end )?multipara monitor with electronic data management system"
        r"|high[ -]end multiparameter modular patient monitor"
        r"|patient monitor with (?:neon[ae]l probe|neonatal probe|nibp,? etco2)"
        r"|multipara bedside monitors? \(?(?:non[ -]?)?invasive\)?"
        r"|(?:high|low)[ -]end patient monitors?"
    ),
    "C_ARM": (
        r"(?:(?:mobile|digital|compact|surgical) )?c[ _-]?arms?"
        r"(?: (?:imaging|x[ -]?ray|fluoroscopy|fluoroscope x\s*-?\s*ray))?(?: (?:machines?|systems?))?"
        r"|c[ -]?arms? with flat panel detectors?"
    ),
    "INFUSION_PUMPS": r"(?:(?:syringe|volumetric|syringe infusion|volumetric infusion|iv infusion|infusion) pumps?)",
}
QUALIFIERS = re.compile(
    r"\b(compatible|maintenance|amc|cmc|disposable|industrial|circuits?|spares?|resuscitators?|"
    r"testers?|calibrators?|simulators?|rental|repair|consumables?|replacement|batter(?:y|ies)|cables?)\b", re.I,
)
ITEM_FIELD = re.compile(
    r"^(?:[^\x00-\x7f][^/]{0,100}/\s*)?(?:item category|description of (?:goods|item)|item description|item title|item name)"
    r"(?:\s*[:：]\s*(.*)|\s*\t+(.+)|\s*)$",
    re.I,
)
GEM_PURCHASE_LABEL = re.compile(r"Item Category", re.I)
GEM_REFERENCE = re.compile(r"\bGEM/\d{4}/[BR]/\d{1,18}\b")
GEM_ITEM_SEPARATOR = re.compile(r"\s+,\s+")
GEM_HEADING_QUANTITY = re.compile(r"\s*\(\s*([1-9]\d{0,7})\s+(?:pieces?|sets?|numbers?)\s*\)\s*$", re.I)
BOQ_HEADERS = {
    "item description", "description of item", "description of goods", "item category", "item name", "product name",
    "name of the item", "name of item", "description of equipment", "equipment name", "name of equipment",
    "name of the equipment", "brief description of goods", "short description of goods", "description of items",
}
QUANTITY_COLUMN = re.compile(
    r"(?:(?:item|total|required) )?(?:quantity|qty)\.?(?: required)?(?: (?:in )?\(?(?:nos?\.?|numbers?|units?|sets?|pcs|pieces?)\)?)?"
)
LOT_HEADER = re.compile(r"(?:lot|schedule|tender)[ .-]*(?:id|no\.?|number|code)|lot")
SERIAL_HEADER = re.compile(r"s[ .]*(?:l?[ .]*n[ .]*o|r)\.?|serial(?: no\.?| number)?")


def purchase_quantity(value):
    """Accept whole equipment counts, never prices, ranges, dates or delivery days."""
    match = re.fullmatch(
        r"0*([1-9][0-9]{0,7})(?:\.0+)?(?:\s*(?:nos?\.?|units?|numbers?|sets?|pcs|pieces?))?",
        value.strip(), re.I,
    )
    return int(match[1]) if match else None


def purchase_columns(header):
    labels = [normalized_cell(label_text(cell)).casefold() for cell in header]
    titles = [i for i, name in enumerate(labels) if name == "item title"]
    descriptions = titles or [i for i, name in enumerate(labels) if name in BOQ_HEADERS or name == "description"]
    counts = [i for i, name in enumerate(labels) if QUANTITY_COLUMN.fullmatch(name)]
    if len(descriptions) != 1 or len(counts) != 1:
        return {}
    fields = {"description": descriptions[0], "quantity": counts[0]}
    for index, name in enumerate(labels):
        if LOT_HEADER.fullmatch(name):
            fields["lot"] = index
        if SERIAL_HEADER.fullmatch(name) or name == "item number":
            fields["serial"] = index
        if name in {"unit", "unit of measure", "uom"}:
            fields["unit"] = index
        if name in {"bid end date/time", "closing date", "submission deadline", "bid submission end date"}:
            fields["deadline"] = index
    return fields


def equipment_category(description):
    # Parenthetical versions and attached standard accessories qualify only the main item.
    description = re.sub(r"\s*\(\s*[vq]\d+\s*\)", "", description.casefold())
    description = re.sub(r"[‐‑–—]", "-", description)
    description = re.split(r"\s+with\s+(?:standard |all )?accessories\b", description, maxsplit=1)[0]
    description = " ".join(description.split()).strip(" .:;")
    description = re.sub(r" as per the attached specifications?$", "", description)
    if QUALIFIERS.search(description):
        return None
    for category, pattern in CATEGORIES.items():
        if re.fullmatch(pattern, description):
            return category
    return None


class VisibleHTML(HTMLParser):
    def __init__(self):
        super().__init__()
        self.parts = []
        self.hidden = 0

    def handle_starttag(self, tag, attrs):
        if tag in {"script", "style", "template"}:
            self.hidden += 1
        elif tag in {"tr", "p", "br", "div", "li", "h1", "h2"}:
            self.parts.append("\n")
        elif tag in {"td", "th"}:
            self.parts.append("\t")

    def handle_endtag(self, tag):
        if tag in {"script", "style", "template"} and self.hidden:
            self.hidden -= 1

    def handle_data(self, data):
        if not self.hidden:
            self.parts.append(data)


def pdf_sections(blob, allow_ocr=True):
    if not blob.startswith(b"%PDF-"):
        raise ValueError("The file header does not match PDF.")
    notes = []
    sections = []
    layout_fields = {}
    destinations = []
    gem_items = {}
    gem_bid = False
    gem_delivery_context = GeMDeliveryContext()
    tessdata = os.environ.get("TESSDATA_PREFIX") or next(
        (path for path in ("/opt/homebrew/share/tessdata", "/usr/local/share/tessdata")
         if os.path.isfile(os.path.join(path, "eng.traineddata"))), None,
    )
    with PDF_EXTRACTION_LOCK, pymupdf.open(stream=blob, filetype="pdf") as pdf:
        if pdf.needs_pass:
            raise ValueError("The PDF is encrypted.")
        remaining = MAX_TEXT
        for index, page in enumerate(islice(pdf, MAX_PAGES), 1):
            text_page = page.get_textpage()
            text = page.get_text(textpage=text_page)
            used_ocr = False
            if len(text.strip()) < 20:
                if not allow_ocr and tessdata and index <= 4:
                    notes.append(f"OCR was paused for low disk space on page {index}.")
                if allow_ocr and tessdata and index <= 4 and max(page.rect.width, page.rect.height) <= 2000:
                    try:
                        with measure("ocr"):
                            text_page = page.get_textpage_ocr(tessdata=tessdata, language="eng", dpi=144, full=True)
                            text = page.get_text(textpage=text_page)
                        used_ocr = True
                    except RuntimeError:
                        notes.append(f"OCR failed on page {index}.")
                if len(text.strip()) < 20:
                    notes.append(f"Page {index} has very little extractable text.")
            location = f"Page {index}"
            sections.append((location, text[:remaining]))
            if index == 1:
                gem_bid = bool(GEM_REFERENCE.search(text) and re.search(r"\bBid Number\b", text, re.I))
            gem_cover = gem_bid and index <= 2 and not gem_items and GEM_PURCHASE_LABEL.search(text)
            page_destinations, layout_lines = [], []
            if len(text) <= remaining and (gem_cover or LAYOUT_SIGNAL.search(text) or
                    (gem_items and "Technical Specifications" in text) or
                    ("address" in text.casefold() and "quantity" in text.casefold() and "consignee" in text.casefold())):
                try:
                    page_fields, page_destinations, layout_lines = pdf_layout(
                        page, text_page, location, used_ocr, gem_cover=gem_cover,
                    )
                    layout_fields[location] = page_fields
                    if gem_cover:
                        for field, _, value in page_fields:
                            if field == "gem_purchase_items":
                                gem_items.update((gem_item_name(item), item) for item in GEM_ITEM_SEPARATOR.split(value))
                except (RuntimeError, ValueError) as exc:
                    notes.append(f"Table geometry could not be read on {location.lower()} ({type(exc).__name__}).")
            if len(text) <= remaining and len(gem_items) > 1 and index > 1:
                bind_gem_delivery_items(
                    layout_lines or pdf_text_lines(page, text_page), page_destinations, gem_items,
                    index, page.rect.height, gem_delivery_context,
                )
            destinations.extend(page_destinations)
            remaining -= min(len(text), remaining)
            if remaining == 0:
                notes.append("Text review was capped at 160,000 characters.")
                break
        if len(pdf) > MAX_PAGES:
            notes.append(f"Review was capped at {MAX_PAGES} pages.")
    return sections, notes, layout_fields, destinations


def _iter_workbook_sheets(blob, kind, max_columns=MAX_COLUMNS):
    if kind == "csv":
        yield 1, "CSV", None, csv.reader(io.StringIO(blob.decode("utf-8-sig")))
    elif kind == "xlsx":
        with ZipFile(io.BytesIO(blob)) as archive:
            members = archive.infolist()
            if len(members) > 300 or sum(member.file_size for member in members) > 40 * 1024 * 1024:
                raise ValueError("Expanded workbook exceeds the local processing budget.")
        book = openpyxl.load_workbook(io.BytesIO(blob), read_only=True, data_only=True, keep_links=False)
        try:
            for index, sheet in enumerate(book.worksheets, 1):
                yield (
                    index,
                    sheet.title,
                    sheet.max_column,
                    sheet.iter_rows(values_only=True, max_col=max_columns + 1),
                )
        finally:
            book.close()
    else:
        book = xlrd.open_workbook(file_contents=blob, on_demand=True)
        try:
            for index in range(book.nsheets):
                sheet = book.sheet_by_index(index)
                end_colx = min(sheet.ncols, max_columns + 1)
                yield (
                    index + 1,
                    sheet.name,
                    sheet.ncols,
                    (sheet.row_values(row, end_colx=end_colx) for row in range(sheet.nrows)),
                )
        finally:
            book.release_resources()


def sheet_rows(blob, kind, notes):
    for sheet_index, name, declared_columns, rows in _iter_workbook_sheets(blob, kind, MAX_COLUMNS):
        if sheet_index > MAX_WORKSHEETS:
            notes.add(f"Review was capped at {MAX_WORKSHEETS} worksheets.")
            break
        if declared_columns and declared_columns > MAX_COLUMNS:
            notes.add(f"Review was capped at {MAX_COLUMNS} columns.")
        if kind == "xlsx" and declared_columns is None:
            notes.add("A worksheet has no declared column count. Later columns may be unread.")
        yield name, rows


@measure("item_classification")
def item_suggestion(description, locator, quantity=None):
    category = equipment_category(description)
    if category is None:
        return None
    return {"description": description[:300], "category": category,
            "location": locator[:160], "quantity": quantity}


def _sheet_summary(checkpoint):
    return {
        "sheet_index": checkpoint["sheet_index"],
        "sheet_name": checkpoint["sheet_name"],
        "status": checkpoint["status"],
        "rows_inspected": checkpoint["rows_inspected"],
        "last_row": checkpoint["last_row"],
        "columns_inspected": checkpoint["columns_inspected"],
        "declared_columns": checkpoint["declared_columns"],
        "columns_truncated": checkpoint["columns_truncated"],
        "items_found": checkpoint["items_found"],
    }


def extract_sheet(
    blob,
    kind,
    *,
    checkpoints=None,
    save_checkpoint=None,
    max_worksheets=MAX_WORKSHEETS,
    max_rows=MAX_ROWS,
    max_columns=MAX_COLUMNS,
    max_items=MAX_SHEET_ITEMS,
):
    saved_checkpoints = {int(k): v for k, v in (checkpoints or {}).items()}
    all_items = []
    seen_items = set()
    notes = set()
    sheets_inspected = []
    omitted_sheets = []
    total_sheets = 0
    completed_sheet_count = 0
    worksheets_this_pass = 0
    remaining = max_rows
    row_limit_note = f"Review was capped at {max_rows:,} rows."
    row_limit_reached = False
    worksheet_limit_reached = False
    column_limit_reached = False
    next_cursor = None
    made_progress = False

    def add_items(candidates):
        for candidate in candidates:
            key = (candidate["location"], candidate["description"], candidate["category"])
            if key not in seen_items:
                seen_items.add(key)
                all_items.append(candidate)

    for sheet_index, name, declared_columns, rows in _iter_workbook_sheets(blob, kind, max_columns):
        total_sheets += 1
        existing = saved_checkpoints.get(sheet_index)
        if (
            existing
            and existing.get("status") == "complete"
            and existing.get("sheet_name", name) == name
        ):
            completed_sheet_count += 1
            if existing.get("columns_truncated"):
                column_limit_reached = True
            add_items(existing.get("items", []))
            notes.update(existing.get("notes", []))
            sheets_inspected.append(_sheet_summary(existing))
            continue

        if row_limit_reached or remaining == 0 or worksheets_this_pass >= max_worksheets:
            if worksheets_this_pass >= max_worksheets and not row_limit_reached and remaining > 0:
                worksheet_limit_reached = True
                notes.add(f"Review was capped at {max_worksheets} worksheets.")
            omitted_sheets.append({"sheet_index": sheet_index, "sheet_name": name})
            if next_cursor is None:
                start_row = (
                    int(existing.get("last_row", 0)) + 1
                    if existing and existing.get("status") == "partial" and existing.get("sheet_name", name) == name
                    else 1
                )
                next_cursor = {"sheet_index": sheet_index, "sheet_name": name, "row": start_row}
            continue

        resuming_partial = bool(
            existing and existing.get("status") == "partial" and existing.get("sheet_name", name) == name
        )
        prior_last_row = int(existing.get("last_row", 0)) if resuming_partial else 0
        description_index = existing.get("description_index") if resuming_partial else None
        quantity_index = existing.get("quantity_index") if resuming_partial else None
        sheet_items = list(existing.get("items", [])) if resuming_partial else []
        sheet_seen = {(item["location"], item["description"], item["category"]) for item in sheet_items}
        sheet_notes = set(existing.get("notes", [])) if resuming_partial else set()
        columns_truncated = bool(existing.get("columns_truncated")) if resuming_partial else False
        max_seen_cols = int(existing.get("columns_inspected", 0)) if resuming_partial else 0

        if declared_columns and declared_columns > max_columns:
            columns_truncated = True
            sheet_notes.add(f"Review was capped at {max_columns} columns.")
        if kind == "xlsx" and declared_columns is None:
            sheet_notes.add("A worksheet has no declared column count. Later columns may be unread.")

        last_row = prior_last_row
        sheet_partial = False
        for index, row in enumerate(islice(rows, prior_last_row, None), prior_last_row + 1):
            if remaining == 0:
                row_limit_reached = True
                sheet_partial = True
                notes.add(row_limit_note)
                break
            remaining -= 1
            last_row = index
            made_progress = True
            if len(row) > max_columns and (
                kind != "xlsx" or any(cell is not None and str(cell).strip() for cell in row[max_columns:])
            ):
                columns_truncated = True
                sheet_notes.add(f"Review was capped at {max_columns} columns.")
            cells = [str(cell).strip() if cell is not None else "" for cell in row[:max_columns]]
            nonempty_col = max((col_idx + 1 for col_idx, val in enumerate(cells) if val), default=0)
            if nonempty_col > max_seen_cols:
                max_seen_cols = nonempty_col
            lowered = [cell.casefold() for cell in cells]
            if "item title" in lowered or any(cell in BOQ_HEADERS for cell in lowered):
                if "item title" in lowered:
                    description_index = lowered.index("item title")
                else:
                    description_index = next(i for i, cell in enumerate(lowered) if cell in BOQ_HEADERS)
                quantity_index = next((i for i, cell in enumerate(lowered) if cell in {"item quantity", "quantity", "qty"}), None)
                continue
            if description_index is None or description_index >= len(cells):
                continue
            quantity = cells[quantity_index] if quantity_index is not None and quantity_index < len(cells) else ""
            suggestion = item_suggestion(
                cells[description_index],
                f"{name}, row {index}",
                int(quantity) if quantity.isdecimal() and len(quantity) <= 8 else None,
            )
            if suggestion:
                key = (suggestion["location"], suggestion["description"], suggestion["category"])
                if key not in sheet_seen:
                    sheet_seen.add(key)
                    sheet_items.append(suggestion)

        status = "partial" if sheet_partial else "complete"
        if status == "complete":
            completed_sheet_count += 1
            worksheets_this_pass += 1
            made_progress = True
        else:
            omitted_sheets.append({"sheet_index": sheet_index, "sheet_name": name})
            if next_cursor is None:
                next_cursor = {"sheet_index": sheet_index, "sheet_name": name, "row": last_row + 1}
        if columns_truncated:
            column_limit_reached = True

        checkpoint_record = {
            "sheet_index": sheet_index,
            "sheet_name": name,
            "status": status,
            "rows_inspected": last_row,
            "last_row": last_row,
            "columns_inspected": max_seen_cols,
            "declared_columns": declared_columns,
            "columns_truncated": columns_truncated,
            "description_index": description_index,
            "quantity_index": quantity_index,
            "items": sheet_items[: max_items + 1],
            "items_found": len(sheet_items),
            "notes": sorted(sheet_notes),
        }
        if save_checkpoint is not None:
            save_checkpoint(checkpoint_record)
        add_items(sheet_items)
        notes.update(sheet_notes)
        sheets_inspected.append(_sheet_summary(checkpoint_record))

    items_capped = len(all_items) > max_items
    if items_capped:
        notes.add(f"Results were capped at {max_items} matched items.")
    resumable = next_cursor is not None
    complete = (not resumable) and (not column_limit_reached) and (not items_capped)
    return {
        "items": all_items[:max_items],
        "fields": {},
        "field_excerpts": {},
        "destinations": [],
        "notes": sorted(notes),
        "sheet_coverage": {
            "parser_version": PARSER_VERSION,
            "total_sheets": total_sheets,
            "inspected_sheet_count": len(sheets_inspected),
            "completed_sheet_count": completed_sheet_count,
            "sheets_inspected": sheets_inspected,
            "omitted_sheets": omitted_sheets,
            "complete": complete,
            "resumable": resumable,
            "made_progress": made_progress,
            "limits": {
                "max_worksheets": max_worksheets,
                "max_rows": max_rows,
                "max_columns": max_columns,
                "max_items": max_items,
            },
            "limits_reached": {
                "worksheets": worksheet_limit_reached,
                "rows": row_limit_reached,
                "columns": column_limit_reached,
                "items": items_capped,
            },
            "next_cursor": next_cursor,
        },
    }


def extract_document(blob, kind, *, allow_ocr=True, checkpoints=None, save_checkpoint=None):
    if kind not in DOCUMENT_TYPES or not blob or len(blob) > MAX_DOCUMENT_BYTES:
        raise ValueError("Choose a supported nonempty file up to 16 MiB.")
    if kind in {"csv", "xls", "xlsx"}:
        with measure("spreadsheet_extraction", len(blob)):
            return {
                **extract_sheet(blob, kind, checkpoints=checkpoints, save_checkpoint=save_checkpoint),
                "parser_version": PARSER_VERSION,
            }
    if kind == "pdf":
        with measure("pdf_extraction", len(blob)):
            sections, notes, layout_fields, destinations = pdf_sections(blob, allow_ocr)
            auction = extract_reverse_auction(sections)
            if auction is not None:
                fields, excerpts, auction_notes = auction
                return {"items": [], "fields": fields, "field_excerpts": excerpts, "destinations": [],
                        "notes": list(dict.fromkeys(auction_notes + notes))[:12],
                        "parser_version": PARSER_VERSION, "reverse_auction": True}
            with PDF_EXTRACTION_LOCK:
                finalization = pdf_buyer_finalization(blob, sections)
                amendment = None if finalization else pdf_amendment(blob, sections)
            if finalization:
                return {"items": [], "fields": {}, "field_excerpts": {}, "destinations": [],
                        "notes": notes, "parser_version": PARSER_VERSION, "buyer_finalization": finalization}
            findings = extract_sections(sections, notes, layout_fields=layout_fields, layout_destinations=destinations)
            if sections:
                fields, items = cover_evidence(sections[0][1], sections=sections)
                if fields:
                    findings["fields"].update(fields)
                    findings["items"] = items or findings["items"]
                    with PDF_EXTRACTION_LOCK:
                        warehouse = warehouse_delivery(blob, fields["bid_reference"]["value"], items)
                    if warehouse:
                        findings["destinations"] = [delivery_record(**warehouse)]
        if amendment:
            findings["amendment"] = amendment
        return findings
    else:
        parser = VisibleHTML()
        parser.feed(blob.decode("utf-8-sig"))
        sections, notes = [("HTML notice", "".join(parser.parts)[:MAX_TEXT])], []
    return extract_sections(sections, notes)


def clean_line(value):
    return "".join(ch for ch in value if ch == "\t" or ch.isprintable()).strip()


def label_text(line):
    # Bilingual GeM fields start after a slash and the local font can emit control characters.
    if "/" in line and re.search(r"[\u0900-\u097f]", line):
        # Older forms print English first, e.g. Bid End Date/Time/<Hindi>.
        # A printed value can follow the second language on the same line.
        first = re.match(
            r"^(Bid (?:Number|End Date/Time|Opening Date/Time)|Dated|Ministry/State Name|Department Name|"
            r"Organi[sz]ation Name|Office Name|Item Category|Total Quantity|Address|S\.?\s*No\.?|"
            r"Consignee(?: Reporting/Officer)?|Quantity|Delivery Days|Technical Specifications)\s*/", line, re.I)
        if first:
            inline = re.search(r"[:：]\s*(\S.*)$", line[first.end():])
            return first[1] + (": " + inline[1] if inline else "")
        if line.casefold().startswith("consignees/reporting officer/") and "quantity/" in line.casefold():
            return "Consignees/Reporting Officer and Quantity"
        english = re.search(r"/\s*([A-Za-z][ -~]*)$", line)
        if english:
            return english[1].strip()
        return re.split(r"/(?=\s*[A-Za-z])", line, maxsplit=1)[-1].strip()
    return line


LABELS = {
    "organization": r"Organi[sz]ation(?: Name)?|Name of Organi[sz]ation|Buyer Organi[sz]ation(?: Name)?",
    "buyer_name": r"Buyer Name|Name of (?:the )?Buyer",
    "office": r"Office Name|Buyer Office(?: Name)?|Name of (?:the )?Office",
    "ministry": r"Ministry(?:/State)? Name|Name of (?:the )?Ministry",
    "department": r"Department Name|Name of (?:the )?Department",
    "bid_reference": r"(?:GeM )?Bid (?:Number|No\.?)|Tender (?:ID|No\.?|Reference(?: No\.?)?)|Quotation No\.?",
    "publication_date": r"Dated|Date of Publication|Publication Date",
    "consignee": (r"Consignee(?:['’]s)? Address|Delivery Location|Delivery(?: Site)? Address|Place of Delivery|"
                  r"Address (?:of (?:the )?Consignee|for Delivery)|परेषिती का पता|डिलीवरी का पता"),
    "consignee_name": r"Consignee Name|Name of (?:the )?Consignee",
    "bid_opening": r"Bid Opening Date/Time|Bid Opening Date",
    "submission_start": r"Bid Start Date\s*/\s*Time|Bid Submission Start Date(?:\s*/\s*Time)?|Submission Start Date(?:\s*/\s*Time)?",
    "submission_deadline": (r"Bid End Date(?:\s*/\s*Time)?|(?:Bid |Tender )?Submission (?:End|Closing) Date(?:\s*/\s*Time| and Time)?|"
                            r"Last Date(?: and Time)? (?:for|of) (?:online )?(?:(?:e-)?Bid |Tender )?(?:Submission|Receipt)"
                            r"(?: of (?:the )?(?:sealed )?(?:(?:e-)?bids?|tenders?|quotations?))?|"
                            r"(?:Tender |Bid )?Closing Date(?: and Time)?|Submission Deadline|"
                            r"(?:Bid|Tender) Submission Due Date(?: and Time)?|"
                            r"बोली (?:जमा करने|प्रस्तुत करने) की अंतिम (?:तिथि|तारीख)(?: और समय)?"),
    "revised_deadline": (r"(?:Revised|Extended|New) (?:Bid End Date\s*/\s*Time|Submission Deadline|"
                         r"Bid Submission End Date(?:\s*/\s*Time)?|Closing Date|Last Date for (?:Bid )?Submission)|"
                         r"Bid (?:is )?extended (?:up )?to|Bid Submission (?:date|deadline) (?:is )?extended (?:up )?to"),
    "revised_opening": r"Revised Bid Opening Date/Time|Revised Opening Date",
    "amendment_date": r"Corrigendum Date|Amendment Date",
    "declared_status": r"Tender Status|Bid Status|Procurement Status",
}

FIELD_LABELS = {
    key: re.compile(r"(?:" + pattern + r")\s*(?:[:：\t]\s*(.*))?", re.I)
    for key, pattern in LABELS.items()
}
DATE_FIELDS = {
    "publication_date", "submission_start", "submission_deadline", "bid_opening", "amendment_date",
    "revised_deadline", "revised_opening",
}
INLINE_DEADLINES = {
    key: re.compile(r"(" + LABELS[key] + r")\s+(\d.+)", re.I)
    for key in ("submission_deadline", "revised_deadline")
}
DEVANAGARI_DIGITS = str.maketrans("०१२३४५६७८९", "0123456789")
MONTH_ABBREVIATIONS = ("jan", "feb", "mar", "apr", "may", "jun", "jul", "aug", "sep", "oct", "nov", "dec")
NAMED_DATE = re.compile(
    r"(\d{1,2})[ -]((?:Jan(?:uary)?|Feb(?:ruary)?|Mar(?:ch)?|Apr(?:il)?|May|Jun(?:e)?|Jul(?:y)?|"
    r"Aug(?:ust)?|Sep(?:t(?:ember)?)?|Oct(?:ober)?|Nov(?:ember)?|Dec(?:ember)?))[,]?[ -](\d{4})(?=$|[ ,])",
    re.I,
)
DATE_VALUE = re.compile(
    r"(?:\d{4}-\d{1,2}-\d{1,2}|\d{1,2}[-/.]\d{1,2}[-/.]\d{4})(?:\s+\d{1,2}:\d{2}(?::\d{2})?(?:\s*[AP]M)?)?",
    re.I,
)
LAYOUT_FIELD_KEYS = ("organization", "buyer_name", "office", "ministry", "department", "bid_opening",
                     "submission_deadline", "revised_deadline")
LAYOUT_SIGNAL = re.compile(
    r"Consignees?\b|Reporting/Officer|Delivery (?:Address|Location|Schedule)|List of Requirements|"
    r"(?:\bQty\b|\bQuantity\b)|"
    + "|".join(LABELS[key] for key in LAYOUT_FIELD_KEYS),
    re.I,
)
GEM_DELIVERY_TERMS = re.compile(
    r"\bAllowed Terms of delivery Delivery: Within ([1-9][0-9]{0,3}) days from the date of receipt of the Purchase Order\. "
    r"The supplier is responsible for delivering the goods directly to the consignee['’]s specified location "
    r"\(([^()]{10,200})\)\.", re.I,
)


def normalized_cell(value):
    return " ".join(clean_line(" ".join((value or "").splitlines())).split())


def _printed_date_parts(value):
    """Recognize explicit Indian dates and clocks without inventing a missing time."""
    value = normalized_cell(value).translate(DEVANAGARI_DIGITS)
    if named := NAMED_DATE.match(value):
        month = MONTH_ABBREVIATIONS.index(named[2][:3].casefold()) + 1
        value = f"{named[1]}-{month:02d}-{named[3]}" + value[named.end():].lstrip(",")
    value = re.sub(r"[,]?\s+(?:at|up ?to|by)\s+", " ", value, flags=re.I)
    value = re.sub(r",\s+(?=\d{1,2}:)", " ", value)
    value = re.sub(r"(?:\s+(?:IST|hrs\.?))+$", "", value, flags=re.I)
    value = re.sub(r"(\d{1,2})[.](\d{2})(?=\s*[ap]\.?m\.?$)", r"\1:\2", value, flags=re.I)
    value = re.sub(r"(\d:\d{2})\s*([ap])\.?m\.?$", r"\1 \2M", value, flags=re.I)
    value = re.sub(r" 12:00 noon$", " 12:00", value, flags=re.I)
    if not DATE_VALUE.fullmatch(value):
        return None
    raw_day, _, clock = value.partition(" ")
    separator = re.search(r"\D", raw_day)[0]
    date_format = "%Y-%m-%d" if re.match(r"\d{4}-", raw_day) else separator.join(("%d", "%m", "%Y"))
    suffix = ""
    if clock:
        meridiem = clock[-2:].casefold() in {"am", "pm"}
        suffix = (" %I:%M" if meridiem else " %H:%M") + (":%S" if clock.count(":") == 2 else "")
        if meridiem:
            value = value[:-2].rstrip() + " " + value[-2:].upper()
            suffix += " %p"
    try:
        parsed = datetime.strptime(value, date_format + suffix)
    except ValueError:
        return None
    if suffix == " %I:%M:%S %p":
        value = parsed.strftime(date_format + " %H:%M:%S")
    return value, parsed.date(), parsed.time() if clock else None


def printed_date(value):
    parts = _printed_date_parts(value)
    return parts[0] if parts else None


def official_value(value):
    return (value and len(value) <= 250 and
            not re.fullmatch(r"(?:n\s*/?\s*a|not applicable|nil|[-–—*]+)", value, re.I))


def positive_integer(value):
    return int(value) if re.fullmatch(r"[1-9][0-9]{0,7}", value) else None


def delivery_record(address, location, quantity=None, **details):
    postal_code = "PIN " + details["reported_pin"] if details.get("reported_pin") else ""
    address_fields = (address, details.get("reported_city"), details.get("reported_district"),
                      details.get("reported_state"), postal_code)
    with measure("geographic_verification"):
        geography = classify_delivery(", ".join(value for value in address_fields if value))
    values = {
        "address": address[:600], "location": location, "quantity": quantity,
        "geography": asdict(geography),
        "district": geography.district, "state": geography.state, "pin_code": geography.pin_code,
        "city": details.get("reported_city"),
        "institution": geography.institution, "excerpt": address[:750],
        **details,
    }
    return values


def delivery_header(row):
    labels = [label_text(cell).casefold() for cell in row]
    columns = {}
    for index, label in enumerate(labels):
        if SERIAL_HEADER.fullmatch(label):
            columns["row"] = index
        if re.match(r"(?:consignee|reporting officer)\b", label) and not re.search(r"address|location", label):
            columns["consignee_name"] = index
        if re.fullmatch(r"(?:(?:consignee|delivery|installation) )?address|delivery location|place of delivery", label):
            columns["address"] = index
        if re.match(r"(?:quantity|qty\b)", label):
            columns["quantity"] = index
            if re.search(r"equipment|product", label):
                columns["service_quantity"] = True
        if re.match(r"delivery days\b", label):
            columns["delivery_days"] = index
        if re.match(r"delivery schedule\b", label):
            columns["installments"] = index
        if re.fullmatch(r"(?:(?:delivery|consignee) )?(?:city|town)(?: name)?", label):
            columns["reported_city"] = index
        if re.fullmatch(r"(?:(?:delivery|consignee) )?district(?: name)?", label):
            columns["reported_district"] = index
        if re.fullmatch(r"(?:(?:delivery|consignee) )?state(?: name)?", label):
            columns["reported_state"] = index
        if re.fullmatch(r"(?:(?:delivery|consignee) )?(?:pin(?:[ -]?code)?|postal code)", label):
            columns["reported_pin"] = index
        if re.fullmatch(r"(?:delivery )?institution(?: name)?", label):
            columns["reported_institution"] = index
        if label in BOQ_HEADERS | {"item title"}:
            columns["reported_item"] = index
    if ("address" in columns or ("reported_city" in columns and "reported_pin" in columns)) and (
        {"row", "consignee_name", "reported_item"} & columns.keys()) and (
        {"quantity", "installments"} & columns.keys()
    ):
        return columns
    return {}


def geometry_delivery(rows, location, table_bounds=None):
    header_index, columns = next(((i, columns) for i, row in enumerate(rows)
                                  if (columns := delivery_header(row))), (-1, {}))
    if not columns:
        return []
    results = []
    for index, row in enumerate(rows[header_index + 1:], header_index + 1):
        if len(row) != len(rows[header_index]):
            continue
        address = row[columns.get("address", columns.get("reported_city"))]
        serial = positive_integer(row[columns["row"]]) if "row" in columns else None
        if "row" in columns and serial is None:
            continue
        if not address or split_quantity_header(address) or not any(char.isalpha() for char in address[0:600]):
            continue
        quantity = purchase_quantity(row[columns["quantity"]]) if "quantity" in columns else None
        name = row[columns["consignee_name"]] if "consignee_name" in columns else None
        days = positive_integer(row[columns["delivery_days"]]) if "delivery_days" in columns else None
        excerpt = " | ".join(cell for cell in row if cell)[:750]
        details = {
            "row": serial, "consignee_name": name if official_value(name) else None,
            "delivery_days": days, "excerpt": excerpt,
            "table_bounds": table_bounds,
        }
        details.update({key: row[column] for key, column in columns.items() if key.startswith("reported_") and row[column]})
        if "reported_item" in details:
            details["item_description"] = details["reported_item"]
        if "installments" in columns and index + 1 < len(rows) and len(rows[index + 1]) == len(row):
            schedule = rows[index + 1][columns["installments"]]
            match = re.search(r"/\s*quanti\s*ty\s+((?:[1-9][0-9]{0,7}\s*)+)$", schedule, re.I)
            if match:
                installments = [int(part) for part in match[1].split()]
                details["installment_quantities"] = installments
                quantity = sum(installments)
                details["excerpt"] = (excerpt + " | " + schedule)[:750]
        if "service_quantity" in columns:
            details["quantity_kind"] = "service_equipment"
        results.append(delivery_record(address, location, quantity, **details))
    return results


def purchase_table(rows, location, *, source_text=""):
    """Read explicit BOQ columns. A price, deposit or aggregate is never an item count."""
    evidence = []
    for start, header in enumerate(rows):
        columns = purchase_columns(header)
        if not columns:
            continue
        if "description" in (value.casefold() for value in header) and "serial" not in columns:
            continue
        if delivery_header(header):
            # An allocation is not an additional purchase.
            return []
        for index, row in enumerate(rows[start + 1:], start + 2):
            if len(row) != len(header) or purchase_columns(row):
                break
            serial = row[columns["serial"]] if "serial" in columns else None
            if serial is not None and not re.fullmatch(r"0*[1-9]\d{0,5}[.)]?", serial):
                continue
            description = row[columns["description"]]
            quantity = purchase_quantity(row[columns["quantity"]])
            if not quantity or not official_value(description):
                continue
            entry = {"location": f"{location} · row {index}", "description": description, "quantity": quantity,
                     "excerpt": " | ".join(cell for cell in row if cell)[:750]}
            if serial:
                entry["row"] = int(serial.rstrip(".)"))
            if "unit" in columns:
                entry["unit"] = row[columns["unit"]][:60]
            if "lot" in columns:
                lot_key = row[columns["lot"]]
                # A split PDF text layer may place underscores in a separate span.
                # Accept a reconstructed HITES identifier only if also printed verbatim.
                parts = re.fullmatch(r"(20\d\d) (HITE|HLL) (\d{4,9}) (\d{1,4}) _ _ _", lot_key)
                if parts and "_".join(parts.groups()) in source_text:
                    lot_key = "_".join(parts.groups())
                if not re.fullmatch(r"(?=[A-Za-z0-9./_-]*\d)[A-Za-z0-9][A-Za-z0-9./_-]{0,89}", lot_key):
                    continue
                entry.update(lot_key=lot_key, lot_label=description)
                if "deadline" in columns:
                    entry["deadline"] = printed_date(row[columns["deadline"]])
            evidence.append(("purchase_row", "Purchase schedule", entry))
            if len(evidence) > MAX_SHEET_ITEMS:
                break
        return evidence
    return []


def allocation_table(raw_rows, location):
    """Read a site matrix only when every column's units reconcile to the row total."""
    if not raw_rows:
        return []
    header = [normalized_cell(cell) for cell in raw_rows[0]]
    if (not 4 <= len(header) <= MAX_COLUMNS or not SERIAL_HEADER.fullmatch(header[0].casefold())
            or header[1].casefold() not in BOQ_HEADERS
            or not re.fullmatch(r"total(?: qty\.?| quantity)?", header[-1], re.I)):
        return []
    sites = header[2:-1]
    if (len(set(sites)) != len(sites) or any(not official_value(site) or
            re.search(r"price|rate|cost|amount|security|tax|GST|₹", site, re.I) for site in sites)):
        return []
    allocations = []
    for raw_row in raw_rows[1:]:
        # Merged ruling can put N independent records in each cell. Split
        # only when all cells contain the same number of explicit lines.
        if len(raw_row) != len(header):
            return []
        serials = (raw_row[0] or "").splitlines()
        cells = [(cell or "").splitlines() for cell in raw_row]
        if len(serials) > 1 and any(len(values) != len(serials) for values in cells):
            return []
        for group in zip(*cells) if len(serials) > 1 else [raw_row]:
            row = [normalized_cell(value) for value in group]
            if not any(row):
                continue
            number, total = positive_integer(row[0]), positive_integer(row[-1])
            counts = [0 if value in {"0", "-", "–", "—"} else positive_integer(value) for value in row[2:-1]]
            if (number != len(allocations) + 1 or not total or not official_value(row[1])
                    or None in counts or sum(counts) != total or len(allocations) >= MAX_SHEET_ITEMS):
                return []
            allocations.append(("site_row", "Delivery allocation", {
                "row": number, "description": row[1], "quantity": total, "sites": dict(zip(sites, counts)),
                "location": f"{location} · row {number}", "excerpt": " | ".join(row)[:750],
            }))
    return allocations


def pdf_text_lines(page, text_page):
    return [
        (line["bbox"], normalized_cell("".join(span["text"] for span in line["spans"])))
        for block in page.get_text("dict", textpage=text_page, flags=0)["blocks"]
        for line in block.get("lines", [])
    ]


def coordinate_fields(lines, found_keys):
    """Find same-baseline buyer cells in unruled forms and scanned pages."""
    by_left_edge = sorted(lines, key=lambda line: line[0][0])
    for box, label in lines:
        label = label_text(label)
        for key in LAYOUT_FIELD_KEYS:
            match = FIELD_LABELS[key].fullmatch(label)
            if key in found_keys or not match or match[1]:
                continue
            value = next((text for other, text in by_left_edge
                          if other[0] - box[2] >= 7 and abs(other[3] - box[3]) <= 4), "")
            if (official_value(value) and not (key == "consignee" and split_quantity_header(value))
                    and not any(pattern.fullmatch(value) for pattern in FIELD_LABELS.values())):
                yield key, label, value


def coordinate_delivery(lines, location):
    """Recover left-aligned address tables with explicit serial and quantity columns."""
    for address_box, label in lines:
        if not re.fullmatch(r"(?:(?:consignee|delivery) )?address|delivery location", label_text(label), re.I):
            continue
        header = sorted(((box, text) for box, text in lines if abs(box[3] - address_box[3]) <= 5),
                        key=lambda cell: cell[0][0])
        columns = delivery_header([label for _, label in header])
        if "row" not in columns or "quantity" not in columns:
            continue
        edges = [box[0] - 6 for box, _ in header]
        edges.append(float("inf"))
        top = max(box[3] for box, _ in header)
        serial_x1, serial_x2 = edges[columns["row"]:columns["row"] + 2]
        anchors = sorted(
            box[3] for box, value in lines
            if serial_x1 <= box[0] < serial_x2 and box[3] > top and positive_integer(value)
        )
        rows = [[label for _, label in header]]
        for index, anchor in enumerate(anchors):
            next_anchor = anchors[index + 1] if index + 1 < len(anchors) else anchor + 50
            cells = []
            for column, left in enumerate(edges[:-1]):
                right = edges[column + 1]
                matches = [(box, value) for box, value in lines
                           if left <= box[0] < right and anchor - 5 <= box[3] < min(anchor + 50, next_anchor - 5)]
                if column in (columns["row"], columns["quantity"], columns.get("delivery_days")):
                    matches = [(box, value) for box, value in matches if abs(box[3] - anchor) <= 5]
                cells.append(" ".join(value for _, value in sorted(matches, key=lambda entry: entry[0][3])))
            rows.append(cells)
        results = geometry_delivery(rows, location)
        if results:
            return results
    return []


@measure("pdf_layout_and_consignee_extraction")
def pdf_layout(page, text_page, location, used_ocr, *, gem_cover=False):
    values, destinations = [], []
    if not used_ocr and (paths := page.get_drawings()):
        content = page.get_text(textpage=text_page)
        for table in page.find_tables(paths=paths).tables:
            if table.col_count > MAX_COLUMNS or table.row_count > MAX_ROWS:
                continue
            raw_rows = table.extract()
            rows = [[normalized_cell(cell) for cell in row] for row in raw_rows]
            if table.col_count == 2:
                for label, value in rows:
                    label = label_text(label)
                    # GeM uses the whole bordered cell for its line-item list, which can span several text lines.
                    if gem_cover and GEM_PURCHASE_LABEL.fullmatch(label) and value:
                        values.append(("gem_purchase_items", label, value))
                        continue
                    if not official_value(value):
                        continue
                    for key in LAYOUT_FIELD_KEYS:
                        match = FIELD_LABELS[key].fullmatch(label)
                        if match and not match[1]:
                            values.append((key, label, value))
            values.extend(purchase_table(rows, location, source_text=content))
            destinations.extend(geometry_delivery(rows, location, [round(position, 1) for position in table.bbox]))
        if re.search(r"\b(?:consignee address|site details|delivery schedule)\b", content, re.I):
            for table in page.find_tables(paths=paths, strategy="lines_strict").tables:
                if table.col_count <= MAX_COLUMNS and table.row_count <= MAX_SHEET_ITEMS + 1:
                    values.extend(allocation_table(table.extract(), location))
    lines = pdf_text_lines(page, text_page)
    values.extend(coordinate_fields(lines, {key for key, _, _ in values}))
    if not destinations:
        destinations = coordinate_delivery(lines, location)
    return values, destinations, lines


def gem_item_name(value):
    value = GEM_HEADING_QUANTITY.sub("", value.casefold())
    return " ".join(re.sub(r"\s*\(\s*q\d+\s*\)\s*$", "", value).split())


def split_quantity_header(value):
    return (not any(c.isalpha() for c in value) or
            value.strip().casefold() in {"q", "quan", "tity", "quantity", "qty", "s.no", "s.no.", "sl. no."}
            or re.fullmatch(r"[\u0900-\u097f�\s]+/", value))


@dataclass
class GeMDeliveryContext:
    title: tuple[int, float, float, str, int | None] | None = None
    section: tuple[int, str, int | None] | None = None
    schedule: tuple[int, float, tuple[int, str, int | None]] | None = None
    table_page: int = 0
    last_row: int = 0


def bind_gem_delivery_items(lines, destinations, items, index, page_height, context):
    """Link an explicit item section to its consignee schedule, including adjacent table pages."""
    events = []
    previous = None
    for box, label in sorted(lines, key=lambda line: (line[0][3], line[0][0])):
        if box[0] > 65:
            continue
        english = label_text(label)
        name = gem_item_name(english)
        if name not in items and previous:
            previous_box, previous_text = previous
            if abs(previous_box[0] - box[0]) <= 5 and 5 <= box[3] - previous_box[3] <= 18:
                combined = f"{previous_text} {english}"
                if gem_item_name(combined) in items:
                    english, name = combined, gem_item_name(combined)
        if name in items:
            quantity = GEM_HEADING_QUANTITY.search(english)
            events.append((box[3], "item", (items[name], int(quantity[1]) if quantity else None)))
        elif english.casefold() == "technical specifications":
            events.append((box[3], "specification", None))
        elif english.casefold() == "consignees/reporting officer and quantity":
            events.append((box[3], "consignees", None))
        previous = (box, label_text(label))
    for destination in destinations:
        if bounds := destination.get("table_bounds"):
            events.append((bounds[1], "table", destination))

    for y, event, value in sorted(events, key=lambda item: item[0]):
        if event == "item":
            context.title = (index, y, page_height, *value)
            context.section = None
            context.schedule = None
        elif event == "specification":
            context.section = None
            context.schedule = None
            if context.title:
                title_page, title_y, title_height, description, quantity = context.title
                if (title_page == index and y - title_y <= 90) or (
                        title_page == index - 1 and title_height - title_y <= 100 and y <= 140):
                    context.section = (title_page, description, quantity)
            context.title = None
        elif event == "consignees":
            context.schedule = (index, y, context.section) if context.section else None
            context.section = None
            context.table_page = index
            context.last_row = 0
        elif context.schedule and value.get("quantity_kind") != "service_equipment":
            heading_page, heading_y, (item_page, description, declared_quantity) = context.schedule
            same_table = heading_page == index and y - heading_y <= 45
            adjacent_table = heading_page < index and index - context.table_page <= 1 and y <= 100
            if not (same_table or adjacent_table) or value.get("row") != context.last_row + 1:
                context.schedule = None
                continue
            if value.get("item_description") and gem_item_name(value["item_description"]) != gem_item_name(description):
                context.schedule = None
                continue
            value["item_description"] = description
            value["item_location"] = f"Page {item_page}"
            value["item_declared_quantity"] = declared_quantity
            value["excerpt"] = (description + " | " + value["excerpt"])[:750]
            context.table_page = index
            context.last_row = value["row"]


@measure("consignee_extraction")
def consignee_rows(lines):
    # GeM renders its delivery schedule as serial, recipient, PIN/address, quantity, days.
    for index, line in enumerate(lines):
        if not re.search(r"Consignees\s*/\s*Reporting Officer and Quantity\s*$", label_text(line), re.I):
            continue
        head = lines[index + 1:index + 22]
        if not any("Address" in part for part in head) or not any("Quantity" in part for part in head):
            continue
        row_start = next((i for i, part in enumerate(head) if part == "1"), None)
        if row_start is None:
            continue
        row = lines[index + 1 + row_start:]
        serial = 1
        while row and row[0] == str(serial):
            pin = next((i for i, part in enumerate(row[1:9], 1)
                        if re.match(r"^(?:PIN(?: Code)?\s*[:-]?\s*)?[1-9]\d{2}\s?\d{3}\b", part, re.I)), None)
            if pin is None:
                break
            end = next((i for i in range(pin + 1, min(len(row)-1, pin + 12))
                        if re.fullmatch(r"[1-9]\d{0,7}", row[i]) and re.fullmatch(r"\d{1,4}", row[i+1])), None)
            if end is None:
                break
            yield " ".join(row[pin:end]), int(row[end])
            row, serial = row[end+2:], serial+1


CONSIGNEE_DETAILS = re.compile(
    r"(?:(?:Consignee|Delivery) )?(?:(City|Town|District|State)(?: Name)?|(PIN(?:[ -]?Code)?|Postal Code))"
    r"\s*[:：\t]\s*(.{1,100})", re.I,
)
SCHEDULE_REFERENCE = re.compile(
    r"(?:NIB|TED|IFB|CFQ|Quotation|Tender) (?:Ref(?:erence)?|No)\.?\s*[:\-]?\s*"
    r"((?:[A-Z][A-Z0-9./&()-]{1,24}/)[A-Z0-9.&() /_-]{2,115}?)"
    r"(?:\s*[, ]\s*(?:Dt\.?|Dated)\s*[:\-]?\s*(\d{1,2}[-./]\d{1,2}[-./]\d{4}))?", re.I,
)
AMENDMENT_HEADING = re.compile(r"(?:Bid )?(?:Corrigendum|Amendment|Addendum)(?:\s*(?:No\.?|[-:–])?\s*[\dIVXL]+)?", re.I)
SUPPORTING_CLAUSES = (
    ("buyer_terms", re.compile(r"\b(?:terms (?:and|&) conditions|buyer.?s? (?:added )?(?:terms|ATC)|letter of bid|integrity pact|"
                               r"additional terms|special conditions of contract|scope of supply)\b", re.I)),
    ("technical_specification", re.compile(r"\b(?:(?:technical|general|equipment|product|buyer) specifications?|"
                                           r"specifications? (?:of|for)|technical requirements?)\b", re.I)),
    ("delivery", re.compile(r"\b(?:consignee address|delivery (?:address|period|schedule|location)|"
                            r"place of (?:delivery|installation)|site details)\b", re.I)),
    ("warranty", re.compile(r"\b(?:comprehensive )?warranty (?:period|for|of|shall|should|must)\b", re.I)),
)


def address_parts(lines):
    """Only consume labelled fields contiguous with an explicit consignee address."""
    result = {}
    for line in lines[:5]:
        match = CONSIGNEE_DETAILS.fullmatch(label_text(line))
        if not match:
            break
        label, value = (match[1] or match[2]).casefold(), match[3].strip()
        if label.startswith(("pin", "postal")):
            label = "pin"
            value = re.sub(r"\s+", "", value)
            if not re.fullmatch(r"[1-9]\d{5}", value):
                break
        elif not official_value(value):
            break
        key = "reported_" + ("city" if label == "town" else label)
        if key in result:
            break
        result[key] = value
    return result


def extract_sections(sections, notes, *, layout_fields=None, layout_destinations=None):
    items, fields, excerpts, purchase_lines = [], {}, {}, []
    rows, lots, site_rows, clauses, references = [], {}, [], {}, {}
    amendment_heading = False
    previous_tail = []
    notes = list(notes)
    layout_fields = layout_fields or {}
    destinations = list(layout_destinations or ())
    geometry_pages = {destination["location"] for destination in destinations}

    def record_purchase(description, location):
        purchase_lines.append(description)
        suggestion = item_suggestion(description, location)
        if suggestion and suggestion not in items:
            items.append(suggestion)

    def record_field(key, value, location, label):
        printed_value = value
        if key in DATE_FIELDS:
            printed = _printed_date_parts(value)
            if printed:
                value, day, clock = printed
            elif key == "revised_deadline":
                notes.append("The published revised submission deadline could not be read as a date.")
                return
            else:
                return
        if (not official_value(value) or (key == "consignee" and split_quantity_header(value))
                or (key in DATE_FIELDS and not DATE_VALUE.fullmatch(value))):
            return
        if key in fields and fields[key]["value"].casefold() != value.casefold():
            if key in DATE_FIELDS:
                _, previous_day, previous_clock = _printed_date_parts(fields[key]["value"])
                if day == previous_day and (clock is None or previous_clock is None or clock == previous_clock):
                    # A date-only label corroborates a clock on the same Indian calendar day.
                    # Keep the printed wording and page that actually supplied the time.
                    if previous_clock is None and clock is not None:
                        fields[key] = {"value": value, "location": location}
                        excerpts[key] = f"{label.split(':')[0]}: {printed_value}"
                    return
            if key not in {"consignee", "consignee_name"}:
                notes.append(f"Conflicting values for {key} in the same document.")
            return
        fields.setdefault(key, {"value": value, "location": location})
        excerpts.setdefault(key, f"{label.split(':')[0]}: {printed_value}")

    for section_number, (location, text) in enumerate(sections):
        lines = [clean_line(line) for line in text.splitlines() if clean_line(line)]
        if section_number < 2:
            amendment_heading |= any(AMENDMENT_HEADING.fullmatch(line) for line in lines[:12])
        for reference in GEM_REFERENCE.findall(text.upper()):
            if len(references) < 16:
                references.setdefault(reference, location)
        for clause, pattern in SUPPORTING_CLAUSES:
            if clause not in clauses and (match := pattern.search(text)):
                clauses[clause] = {"kind": clause, "location": location,
                                   "excerpt": normalized_cell(text[max(0, match.start() - 30):match.end() + 170])}
        page_fields = layout_fields.get(location, [])
        geometry_keys = {key for key, _, _ in page_fields}
        for key, label, value in page_fields:
            if key == "purchase_row":
                if len(rows) >= MAX_SHEET_ITEMS:
                    notes.append("Review was capped at 100 purchase rows.")
                    continue
                if lot_key := value.get("lot_key"):
                    if previous := lots.get(lot_key):
                        if any(previous.get(name) != value.get(name) for name in ("description", "quantity", "deadline")):
                            notes.append("Conflicting values for a published lot in the same document.")
                        continue
                    lots[lot_key] = value
                rows.append(value)
                purchase_lines.append(value["description"])
                item = item_suggestion(value["description"], value["location"], value["quantity"])
                if item:
                    if lot_key:
                        item.update(lot_key=lot_key, description=f"{item['description']} ({lot_key})")
                    if value.get("unit"):
                        item["unit"] = value["unit"]
                    items.append(item)
            elif key == "site_row":
                if len(site_rows) < MAX_SHEET_ITEMS:
                    site_rows.append(value)
                else:
                    notes.append("Review was capped at 100 site allocations.")
            elif key == "gem_purchase_items":
                for description in GEM_ITEM_SEPARATOR.split(value):
                    record_purchase(description, location)
            else:
                record_field(key, value, location, label)
        skip_suggestions = False
        page_labels = {}
        for index, line in enumerate(lines):
            label = label_text(line)
            if section_number < 5 and (identity := SCHEDULE_REFERENCE.fullmatch(normalized_cell(label))):
                record_field("bid_reference", identity[1], location, "Tender reference")
                if identity[2]:
                    record_field("publication_date", identity[2], location, "Dated")
                continue
            if re.search(r"(?:searched strings|search results).*GeMARPTS|GeMARPTS.*(?:search result|suggest)", label, re.I):
                skip_suggestions = True
            if re.match(r"(?:Item Details|Bid Details|Technical Specifications)\s*$", label, re.I):
                skip_suggestions = False
            if skip_suggestions:
                continue
            following = lines[index + 1] if index + 1 < len(lines) else ""
            field = ITEM_FIELD.fullmatch(label)
            if field and "purchase_row" not in geometry_keys and not (
                    "gem_purchase_items" in geometry_keys and GEM_PURCHASE_LABEL.fullmatch(label)):
                record_purchase((field[1] or field[2] or following).strip(), location)
            if total := re.fullmatch(r"Total Quantity(?:\s*[:：-]?\s*([1-9][0-9]{0,7})|\s*[:：]?)", label, re.I):
                amount = total[1] or following
                if positive_integer(amount):
                    record_field("total_quantity", amount, location, label)
            for key, pattern in FIELD_LABELS.items():
                if key in geometry_keys:
                    continue
                if (inline := INLINE_DEADLINES.get(key)) and (matched_date := inline.fullmatch(label)):
                    record_field(key, matched_date[2], location, matched_date[1])
                    continue
                match = pattern.fullmatch(label)
                if match is None:
                    continue
                if key in {"consignee", "consignee_name"} and location in geometry_pages and not match[1]:
                    continue
                value = (match[1] or following).strip()
                if key == "consignee" and split_quantity_header(value):
                    continue
                if key == "bid_reference" and not re.fullmatch(r"(?:GEM/\d{4}/[BR]/\d{1,18}|[A-Za-z0-9_./&()-]{4,110})", value, re.I):
                    continue
                if not official_value(value) or any(p.fullmatch(label_text(value)) for p in FIELD_LABELS.values()):
                    continue
                record_field(key, value, location, label)
                page_labels.setdefault(key, []).append((index if match[1] else index + 1, value, f"{label.split(':')[0]}: {value}"))
        named = page_labels.get("consignee_name", [])
        last_address = -1
        for index, address, excerpt in page_labels.get("consignee", []):
            adjacent_names = [value for line, value, _ in named if last_address < line < index and index - line <= 3]
            if len(named) == len(page_labels["consignee"]) == 1:
                adjacent_names = [named[0][1]]
            name = adjacent_names[0] if len(adjacent_names) == 1 else None
            parts = address_parts(lines[index + 1:index + 6])
            if not any(destination["address"].casefold() == address.casefold() and
                       all(destination.get(key) == value for key, value in parts.items()) for destination in destinations):
                if parts:
                    excerpt = " | ".join([excerpt, *lines[index + 1:index + 1 + len(parts)]])[:750]
                destinations.append(delivery_record(address, location, consignee_name=name, excerpt=excerpt, **parts))
            last_address = index
        if location not in geometry_pages:
            for address, quantity in consignee_rows(previous_tail + lines):
                if not any(d["location"] == location and d["address"] == address for d in destinations):
                    destinations.append(delivery_record(address, location, quantity))
        # Carry only the adjacent schedule heading, never a row already read.
        previous_tail = [line for line in lines[-3:] if "Consignees/Reporting Officer and Quantity" in label_text(line)]
    for buyer_key in ("buyer_name", "organization"):
        if buyer_key in fields:
            fields["buyer"] = fields[buyer_key]
            excerpts["buyer"] = excerpts[buyer_key]
            break
    bid_reference = fields.get("bid_reference", {}).get("value", "")
    if not destinations and GEM_REFERENCE.fullmatch(bid_reference) and "/B/" in bid_reference:
        terms = [(location, match) for location, value in sections[:12]
                 for match in GEM_DELIVERY_TERMS.finditer(normalized_cell(value))]
        if len(terms) == 1:
            location, match = terms[0]
            address = match[2].strip()
            if official_value(address):
                destinations.append(delivery_record(address, location, delivery_days=int(match[1]), excerpt=match[0]))
    single_purchase = (
        len(purchase_lines) == len(items) == 1 and not notes and not lots and not site_rows
        and not amendment_heading and not fields.keys() & {"amendment_date", "revised_deadline", "revised_opening"}
        and not (references.keys() - {bid_reference.upper()})
    )
    if (single_purchase and len(destinations) == 1
            and not re.search(r"[,;+\n]|\b(?:package|accessories|along with|and|with)\b", purchase_lines[0], re.I)):
        destination = destinations[0]
        consignee = fields.get("consignee")
        labelled = bool(consignee and consignee["value"] == destination["address"]
                        and consignee["location"] == destination["location"])
        # Count *all* published lines above, including non-qualifying goods. A unique
        # qualifying category alone does not establish a single-purchase original.
        unique_original = (bid_reference and destination.get("geography", {}).get("status") == "verified"
                           and (labelled or destination.get("delivery_days") or destination.get("quantity")))
        counts = {count for count in (items[0].get("quantity"), destination.get("quantity"),
                  destination.get("item_declared_quantity"), positive_integer(fields.get("total_quantity", {}).get("value", "")))
                  if count is not None}
        if (not destination.get("item_description") and not destination.get("reported_item")
                and destination.get("quantity_kind") != "service_equipment" and len(counts) <= 1
                and (unique_original or labelled and destination["location"] == items[0]["location"])):
            destination["item_description"] = items[0]["description"]
            destination["item_location"] = items[0]["location"]
            destination["item_binding"] = "single_purchase"
    # A delivery schedule independently confirms the quantity of the only purchase category.
    if single_purchase and "total_quantity" in fields and destinations and len(destinations) <= 100:
        total = int(fields["total_quantity"]["value"])
        if (all(d["quantity"] is not None and d.get("quantity_kind") != "service_equipment"
                and d.get("item_declared_quantity") in (None, total)
                and d.get("item_description") in (None, items[0]["description"])
                and (not d.get("reported_item") or equipment_category(d["reported_item"]) == items[0]["category"])
                for d in destinations)
                and items[0]["quantity"] in (None, total)
                and sum(d["quantity"] for d in destinations) == total):
            items[0]["quantity"] = total
            for destination in destinations:
                destination["item_description"] = destination.get("reported_item") or items[0]["description"]
    for item in items:
        if item["quantity"] is not None:
            continue
        linked = [destination for destination in destinations if destination.get("item_description") == item["description"]]
        declared = {destination["item_declared_quantity"] for destination in linked if destination.get("item_declared_quantity")}
        if len(declared) == 1 and all(destination["quantity"] is not None for destination in linked):
            quantity = declared.pop()
            if sum(destination["quantity"] for destination in linked) <= quantity:
                item["quantity"] = quantity
        elif len(declared) > 1 and all(destination["quantity"] is not None and destination.get("item_declared_quantity")
                                     for destination in linked):
            allocations = {}
            for destination in linked:
                scope = destination["item_location"], destination["item_declared_quantity"]
                allocations[scope] = allocations.get(scope, 0) + destination["quantity"]
            if all(allocated == declared_quantity for (_, declared_quantity), allocated in allocations.items()):
                item["quantity"] = sum(allocations.values())
    if len(destinations) > 100:
        notes.append("Delivery evidence review was capped at 100 rows.")
    if not any(len(text.strip()) >= 20 for _, text in sections):
        notes.append("No readable notice text was found. Check the original and OCR configuration.")
    if len(items) > MAX_SHEET_ITEMS:
        notes.append("Review was capped at 100 qualifying purchase lines.")
    # A note cap must never hide a conflict or an unread page from consumers.
    notes = list(dict.fromkeys(notes))
    result = {"items": items[:100], "fields": fields, "field_excerpts": excerpts, "destinations": destinations[:100],
              "notes": notes[:12], "parser_version": PARSER_VERSION}
    if len(notes) > 12:
        result["review_required"] = True
    if rows:
        result["purchase_rows"] = rows
    if lots:
        result["lots"] = list(lots.values())
    if site_rows:
        result["site_allocations"] = site_rows
    if clauses:
        result["supporting_clauses"] = list(clauses.values())
    if references:
        result["recognized_references"] = [{"value": key, "location": where} for key, where in references.items()]
    if amendment_heading or fields.keys() & {"amendment_date", "revised_deadline", "revised_opening"}:
        result["document_role"] = "corrigendum"
    return result
