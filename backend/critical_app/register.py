"""Official-ID and text search and filtered CSV and Excel exports for the local register."""

import csv
from datetime import datetime
from io import BytesIO, StringIO
from typing import Annotated, Literal
from uuid import UUID

from fastapi import APIRouter, HTTPException, Query, Response
from openpyxl import Workbook
from pydantic import AwareDatetime, BaseModel, Field
from sqlalchemy import text
from sqlalchemy.exc import SQLAlchemyError

from critical_app.database import database_engine
from critical_app.overview import IST, Tender, read_tender_register

router = APIRouter(prefix="/tenders")
XLSX_TYPE = "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet"


class ExportInput(BaseModel):
    ids: list[UUID] = Field(min_length=1, max_length=10_000)
    format: Literal["xlsx", "csv"] = "xlsx"
    evaluated_at: AwareDatetime | None = None
    snapshot_tokens: dict[UUID, str] | None = Field(default=None, max_length=10_000)


@router.get("/search")
def search_tenders(q: Annotated[str, Query(min_length=1, max_length=180)]):
    query = q.strip()
    if not query:
        return {"ids": []}
    try:
        with database_engine().connect() as connection:
            connection.exec_driver_sql("SET LOCAL pg_trgm.similarity_threshold = 0.45")
            return {"ids": list(connection.execute(text("""
                SELECT id FROM tenders
                WHERE (
                    lower(official_id)=lower(:q) OR lower(verified_reference)=lower(:q)
                    OR to_tsvector('simple', title || ' ' || official_id || ' ' || coalesce(verified_reference,''))
                        @@ websearch_to_tsquery('simple', :q)
                    OR title OPERATOR(public.%) :q
                )
                ORDER BY (lower(coalesce(verified_reference,official_id))=lower(:q)) DESC, title, id
                LIMIT 500
            """), {"q": query}).scalars())}
    except SQLAlchemyError:
        raise HTTPException(503, "Search is unavailable. Check database readiness.") from None


def safe_spreadsheet_text(value):
    if isinstance(value, str) and value.lstrip()[:1] in ("=", "+", "-", "@"):
        return "'" + value
    if isinstance(value, datetime):
        return value.astimezone(IST).isoformat()
    if hasattr(value, "isoformat"):
        return value.isoformat()
    return value


EXPORT_COLUMNS = (
    "Title or listing label", "Tender ID / listing reference", "Source", "Buyer", "Consignee",
    "Delivery region", "Equipment", "Published", "Deadline date", "Deadline with time",
    "Procurement status", "Review status", "Official notice URL", "GTE listing closing time",
    "Document closing time under review", "Verification status", "Last observed official status",
    "Official status observed at", "Status freshness", "Deadline confidence", "Submission opens",
    "Published submission close", "Submission window checked at", "Legal holds", "Legal verification",
    "Evaluated at", "Primary disposition", "Procurement stage", "Equipment verification",
    "Confirmed target delivery", "Equipment and verified delivery regions", "Regional quantities by equipment",
    "Total quantity", "Reference type", "Title source", "Effective deadline", "Last checked",
)


def export_row(tender: Tender):
    destinations = "\n".join(
        f"{key} → {', '.join(regions)}"
        for key, regions in sorted(tender.verified_equipment_regions.items())
    )
    quantities = "\n".join(
        f"{item['category_key']} ({item['item']}) → {region} = {quantity} {item['unit'] or ''}".strip()
        for item in tender.regional_quantities for region, quantity in sorted(item["by_region"].items())
    )
    deadline = tender.deadline or tender.deadline_date
    if tender.deadline_verification == "published_window":
        deadline = tender.submission_closes_at
    values = (
        tender.title, tender.id, tender.source, tender.buyer, tender.institution,
        tender.region, tender.category, tender.published, tender.deadline_date, tender.deadline,
        tender.effective_procurement_status, tender.review_state, tender.url, tender.gte_reported_closing,
        tender.original_closing_under_review, tender.status, tender.official_status,
        tender.official_status_observed_at, tender.status_freshness, tender.deadline_verification,
        tender.submission_opens_at, tender.submission_closes_at, tender.submission_window_checked_at,
        ", ".join(tender.legal_holds), tender.dimensions.legal, tender.evaluated_at,
        tender.primary_disposition, tender.procurement_stage, tender.equipment_verification,
        "Yes" if tender.target_region_confirmed else "No", destinations, quantities, tender.quantity,
        "Listing reference" if tender.listing_reference_only else "Tender ID",
        "Generated summary" if tender.synthesized_title else "", deadline, tender.checked,
    )
    return tuple(safe_spreadsheet_text(value) for value in values)


@router.post("/export", response_class=Response)
def export_tenders(selection: ExportInput):
    ids = list(dict.fromkeys(selection.ids))
    if (selection.snapshot_tokens is None) != (selection.evaluated_at is None):
        raise HTTPException(422, "Include both the register time and the selected row snapshots.")
    try:
        with database_engine().begin() as connection:
            connection.exec_driver_sql("SET TRANSACTION ISOLATION LEVEL REPEATABLE READ, READ ONLY")
            evaluated_at = connection.scalar(text("SELECT transaction_timestamp()"))
            records = read_tender_register(connection, evaluated_at, ids=ids)
    except SQLAlchemyError:
        raise HTTPException(503, "The local register could not be exported.") from None
    by_id = {item.key: item for item in records}
    if not by_id:
        raise HTTPException(404, "The selected tenders are no longer in the register.")
    if len(by_id) != len(ids):
        raise HTTPException(409, "A selected tender has changed. Refresh the register and export again.")
    rows = [by_id[key] for key in ids]
    if selection.evaluated_at is not None:
        # Compare a fresh evaluation with the original row, including time-dependent
        # gates and all exported evidence. Never reuse a stale active status.
        if selection.evaluated_at > evaluated_at:
            raise HTTPException(422, "The register time is in the future.")
        for item in rows:
            item.evaluated_at = selection.evaluated_at.astimezone(evaluated_at.tzinfo)
            if selection.snapshot_tokens.get(item.key) != item.snapshot_token:
                raise HTTPException(409, "The selected evidence or status has changed. Refresh and export again.")
    fields = (export_row(tender) for tender in rows)
    if selection.format == "csv":
        csv_stream = StringIO(newline="")
        writer = csv.writer(csv_stream)
        writer.writerow(EXPORT_COLUMNS)
        writer.writerows(fields)
        content = csv_stream.getvalue().encode("utf-8-sig")
        media_type = "text/csv"
    else:
        book = Workbook(write_only=True)
        sheet = book.create_sheet(title="Tenders")
        sheet.append(EXPORT_COLUMNS)
        for row in fields:
            sheet.append(row)
        stream = BytesIO()
        book.save(stream)
        content = stream.getvalue()
        media_type = XLSX_TYPE
    return Response(content, media_type=media_type, headers={
        "Content-Disposition": f'attachment; filename="criticalcare-tenders.{selection.format}"',
        "Cache-Control": "no-store",
    })
