"""Read the saved evidence behind a tender's review status."""

from datetime import date, datetime
from typing import Literal
from uuid import UUID

from fastapi import APIRouter, HTTPException
from pydantic import BaseModel
from sqlalchemy import text
from sqlalchemy.exc import SQLAlchemyError

from critical_app.database import database_engine
from critical_app.documents import DocumentRecord, ReviewRecord, read_documents, read_review_history
from critical_app.regional_quantities import read_regional_quantities
from critical_app.verification import PendingManualAmendment, VerificationRecord, read_pending_manual_amendments, read_verifications

router = APIRouter()


class ItemEvidence(BaseModel):
    id: str
    confirmable: bool
    description: str
    category: str | None
    classification: str
    evidence: str | None
    evidence_url: str | None


class RegionEvidence(BaseModel):
    region: str
    evidence: str
    evidence_url: str


class NoticeLink(BaseModel):
    label: str
    url: str


class ListingEvidence(BaseModel):
    observed_at: datetime
    listing_url: str
    notice_url: str | None
    linked_notices: list[NoticeLink]
    listed_dates: dict[str, str]


class ListingCheck(BaseModel):
    status: str
    checked_at: datetime
    listing_url: str
    previous_dates: dict[str, str]
    observed_dates: dict[str, str]


class AutomaticEvidence(BaseModel):
    field: str
    value: str
    location: str
    excerpt: str
    source_url: str
    document_hash: str | None
    parser_version: str
    observed_at: datetime


class LotEvidence(BaseModel):
    lot_key: str
    lot_label: str
    deadline_date: date | None
    deadline_at: datetime | None
    legal_status: Literal['unknown', 'open', 'closed', 'cancelled', 'withdrawn']
    official_url: str
    source_digest: str | None
    observed_at: datetime


class TenderEvidence(BaseModel):
    automatic_evidence: list[AutomaticEvidence]
    items: list[ItemEvidence]
    regions: list[RegionEvidence]
    observations: list[ListingEvidence]
    documents: list[DocumentRecord]
    review_decisions: list[ReviewRecord]
    verifications: list[VerificationRecord]
    pending_manual_amendments: list[PendingManualAmendment]
    listing_checks: list[ListingCheck]
    regional_quantities: list[dict]
    lots: list[LotEvidence]


def notice_links(payload: dict) -> list[NoticeLink]:
    entries = payload.get("linked_notices")
    if not isinstance(entries, list):
        return []
    return [
        NoticeLink(label=entry["label"], url=entry["url"])
        for entry in entries
        if isinstance(entry, dict)
        and isinstance(entry.get("label"), str)
        and isinstance(entry.get("url"), str)
    ]


def listed_dates(payload: dict) -> dict[str, str]:
    keys = ("listed_pre_bid_date", "listed_start_date", "listed_end_date", "listed_extension_date",
            "listed_closing", "listed_opening", "source_start_timestamp", "source_end_timestamp")
    return {key: payload[key] for key in keys if isinstance(payload.get(key), str)}


@router.get("/tenders/{tender_id}/evidence", response_model=TenderEvidence)
def read_tender_evidence(tender_id: UUID) -> TenderEvidence:
    parameters = {"id": tender_id}
    try:
        with database_engine().begin() as connection:
            connection.exec_driver_sql("SET TRANSACTION ISOLATION LEVEL REPEATABLE READ, READ ONLY")
            if not connection.scalar(text("SELECT 1 FROM tenders WHERE id = :id"), parameters):
                raise HTTPException(404, "Tender record not found.")
            items = connection.execute(text("""
                SELECT CAST(i.id AS text) AS id, (i.item_key LIKE 'doc:%' AND i.classification <> 'excluded') AS confirmable,
                    i.description, c.label AS category, i.classification, i.evidence, i.evidence_url
                FROM tender_items i
                LEFT JOIN categories c ON c.key = i.category_key
                WHERE i.tender_id = :id
                ORDER BY i.id
            """), parameters).mappings().all()
            regions = connection.execute(text("""
                SELECT r.label AS region, tr.evidence, tr.evidence_url
                FROM current_tender_regions tr JOIN regions r ON r.key = tr.region_key
                WHERE tr.tender_id = :id
                ORDER BY r.sort_order
            """), parameters).mappings().all()
            observations = connection.execute(text("""
                SELECT observed_at, listing_url, payload ->> 'url' AS notice_url, payload
                FROM source_observations
                WHERE tender_id = :id
                ORDER BY observed_at DESC, id DESC
                LIMIT 20
            """), parameters).mappings().all()
            checks = connection.execute(text("""
                SELECT status,checked_at,listing_url,previous,observed
                FROM listing_verification_checks WHERE tender_id=:id ORDER BY id DESC LIMIT 20
            """), parameters).mappings().all()
            automatic = connection.execute(text("""
                SELECT field,value,location,excerpt,source_url,document_hash,parser_version,observed_at
                FROM verification_evidence WHERE tender_id=:id ORDER BY id DESC LIMIT 150
            """), parameters).mappings()
            lots = connection.execute(text("""
                SELECT lot_key,lot_label,deadline_date,deadline_at,legal_status,official_url,source_digest,observed_at
                FROM tender_lots WHERE tender_id=:id ORDER BY source_key,lot_key
            """), parameters).mappings()
            return TenderEvidence(
                automatic_evidence=[AutomaticEvidence.model_validate(row) for row in automatic],
                items=[ItemEvidence.model_validate(row) for row in items],
                regions=[RegionEvidence.model_validate(row) for row in regions],
                observations=[
                    ListingEvidence(
                        observed_at=row["observed_at"], listing_url=row["listing_url"],
                        notice_url=row["notice_url"], linked_notices=notice_links(row["payload"]),
                        listed_dates=listed_dates(row["payload"]),
                    )
                    for row in observations
                ],
                documents=read_documents(connection, tender_id),
                regional_quantities=read_regional_quantities(connection, tender_id),
                lots=[LotEvidence.model_validate(row) for row in lots],
                review_decisions=read_review_history(connection, tender_id),
                verifications=read_verifications(connection, tender_id),
                pending_manual_amendments=read_pending_manual_amendments(connection, tender_id),
                listing_checks=[
                    ListingCheck(status=row["status"], checked_at=row["checked_at"], listing_url=row["listing_url"],
                                 previous_dates=listed_dates(row["previous"]),
                                 observed_dates=listed_dates(row["observed"] or {}))
                    for row in checks
                ],
            )
    except (ValueError, SQLAlchemyError):
        raise HTTPException(503, "Tender evidence is unavailable. Check local database readiness.") from None
