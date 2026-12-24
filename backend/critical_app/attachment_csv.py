"""Parse and checkpoint a reviewed GeM BOQ line-item CSV."""

import csv
from io import StringIO
from itertools import islice
import re

from critical_app.document_extract import MAX_COLUMNS, MAX_ROWS, MAX_SHEET_ITEMS, PARSER_VERSION


def extract_boq_csv(body, *, checkpoints, save_checkpoint, item_suggestion):
    saved = (checkpoints or {}).get(1)
    resuming_partial = bool(saved and saved.get("status") == "partial" and saved.get("sheet_name") == "CSV")
    if saved and saved.get("status") == "complete" and saved.get("sheet_name") == "CSV":
        items = list(saved.get("items", []))
        items_capped = len(items) > MAX_SHEET_ITEMS
        notes = list(saved.get("notes", []))
        if items_capped and "Review was capped at 100 qualifying purchase lines." not in notes:
            notes.append("Review was capped at 100 qualifying purchase lines.")
        return {
            "items": items[:MAX_SHEET_ITEMS], "fields": {}, "field_excerpts": {}, "destinations": [],
            "notes": notes, "parser_version": PARSER_VERSION, "layout": "gem_boq_line_items",
            "sheet_coverage": {
                "parser_version": PARSER_VERSION, "total_sheets": 1,
                "inspected_sheet_count": 1, "completed_sheet_count": 1,
                "sheets_inspected": [{
                    "sheet_index": 1, "sheet_name": "CSV", "status": "complete",
                    "rows_inspected": saved.get("rows_inspected", 0), "last_row": saved.get("last_row", 0),
                    "columns_inspected": saved.get("columns_inspected", 0),
                    "declared_columns": saved.get("declared_columns"), "columns_truncated": False,
                    "items_found": len(items),
                }],
                "omitted_sheets": [], "complete": not items_capped, "resumable": False,
                "made_progress": False,
                "limits": {"max_worksheets": 1, "max_rows": MAX_ROWS, "max_columns": MAX_COLUMNS, "max_items": MAX_SHEET_ITEMS},
                "limits_reached": {"worksheets": False, "rows": False, "columns": False, "items": items_capped},
                "next_cursor": None,
            },
        }
    rows = csv.reader(StringIO(body.decode("utf-8-sig")), strict=True)
    header = next(rows)
    normal_headers = [cell.strip().casefold() for cell in header]
    if len(normal_headers) != len(set(normal_headers)) or not {"item title", "item quantity"} <= set(normal_headers):
        raise ValueError("The official BOQ did not contain its item and quantity columns.")
    by_name = {name: index for index, name in enumerate(normal_headers)}
    prior_last_row = int(saved.get("last_row", 1)) if resuming_partial else 1
    skip_data_rows = max(0, prior_last_row - 1)
    items = list(saved.get("items", [])) if resuming_partial else []
    seen = {(item["location"], item["description"], item["category"]) for item in items}
    notes = []
    last_row = prior_last_row
    row_limit_reached = False
    made_progress = False
    for offset, row in enumerate(islice(rows, skip_data_rows, skip_data_rows + MAX_ROWS + 1), 1):
        number = prior_last_row + offset
        if offset > MAX_ROWS:
            notes.append(f"Review was capped at {MAX_ROWS} rows.")
            row_limit_reached = True
            break
        last_row = number
        made_progress = True
        if not any(cell.strip() for cell in row):
            continue
        if len(row) != len(header):
            raise ValueError("A BOQ row did not match its header.")
        quantity_text = row[by_name["item quantity"]].strip()
        quantity = int(quantity_text) if re.fullmatch(r"[1-9][0-9]{0,7}", quantity_text) else None
        title = row[by_name["item title"]].strip()
        item = item_suggestion(title, f"CSV, row {number}", quantity)
        if item is None:
            continue
        for label, key in (("unit of measure", "unit"),
                           ("delivery period (in number of days)", "delivery_days")):
            index = by_name.get(label)
            if index is not None and row[index].strip():
                item[key] = row[index].strip()[:80]
        key = (item["location"], item["description"], item["category"])
        if key not in seen:
            seen.add(key)
            items.append(item)
        if len(items) > MAX_SHEET_ITEMS:
            notes.append("Review was capped at 100 qualifying purchase lines.")
            break
    items_capped = len(items) > MAX_SHEET_ITEMS
    status = "partial" if row_limit_reached else "complete"
    checkpoint_record = {
        "sheet_index": 1, "sheet_name": "CSV", "status": status,
        "rows_inspected": last_row, "last_row": last_row,
        "columns_inspected": len(header), "declared_columns": len(header),
        "columns_truncated": False, "items": items[: MAX_SHEET_ITEMS + 1],
        "items_found": len(items), "notes": notes,
    }
    if save_checkpoint is not None:
        save_checkpoint(checkpoint_record)
    next_cursor = {"sheet_index": 1, "sheet_name": "CSV", "row": last_row + 1} if row_limit_reached else None
    return {
        "items": items[:MAX_SHEET_ITEMS], "fields": {}, "field_excerpts": {}, "destinations": [],
        "notes": notes, "parser_version": PARSER_VERSION, "layout": "gem_boq_line_items",
        "sheet_coverage": {
            "parser_version": PARSER_VERSION, "total_sheets": 1,
            "inspected_sheet_count": 1, "completed_sheet_count": 1 if status == "complete" else 0,
            "sheets_inspected": [{
                "sheet_index": 1, "sheet_name": "CSV", "status": status,
                "rows_inspected": last_row, "last_row": last_row,
                "columns_inspected": len(header), "declared_columns": len(header),
                "columns_truncated": False, "items_found": len(items),
            }],
            "omitted_sheets": [{"sheet_index": 1, "sheet_name": "CSV"}] if row_limit_reached else [],
            "complete": (not row_limit_reached) and (not items_capped),
            "resumable": row_limit_reached,
            "made_progress": made_progress,
            "limits": {"max_worksheets": 1, "max_rows": MAX_ROWS, "max_columns": MAX_COLUMNS, "max_items": MAX_SHEET_ITEMS},
            "limits_reached": {"worksheets": False, "rows": row_limit_reached, "columns": False, "items": items_capped},
            "next_cursor": next_cursor,
        },
    }
