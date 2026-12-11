"""Record explicit operator checks against public official procurement evidence."""

from datetime import date, datetime, time
import re
from typing import Annotated, Literal
from urllib.parse import urlsplit
from uuid import UUID
from zoneinfo import ZoneInfo

from fastapi import APIRouter, HTTPException
from pydantic import BaseModel, StringConstraints, model_validator
from sqlalchemy import text
from sqlalchemy.exc import IntegrityError, SQLAlchemyError

from critical_app.amendment_documents import UPLOAD_HOST
from critical_app.database import database_engine

router = APIRouter()
IST = ZoneInfo("Asia/Kolkata")
ShortText = Annotated[str, StringConstraints(strip_whitespace=True, min_length=1, max_length=250)]


class VerificationInput(BaseModel):
    status: Literal["open", "closed", "cancelled", "withdrawn", "unknown"]
    source_url: Annotated[str, StringConstraints(strip_whitespace=True, min_length=1, max_length=1600)]
    notes: Annotated[str, StringConstraints(strip_whitespace=True, min_length=1, max_length=1500)]
    region_key: ShortText | None = None
    consignee: ShortText | None = None
    buyer: ShortText | None = None
    official_reference: ShortText | None = None
    deadline_date: date | None = None
    deadline_time: time | None = None
    reviewed_document_id: UUID | None = None

    @model_validator(mode="after")
    def require_evidence_fields(self):
        if self.status == "open" and not self.deadline_date:
            raise ValueError("Supply the official submission deadline date for an open tender.")
        if self.deadline_time and (
            not self.deadline_date or self.deadline_time.tzinfo
            or self.deadline_time.second or self.deadline_time.microsecond
        ):
            raise ValueError("Supply a date and an exact published IST time in HH:MM.")
        if self.region_key and not self.consignee:
            raise ValueError("Name the documented delivery institution for this region.")
        if self.consignee and "region_key" not in self.model_fields_set:
            raise ValueError("Choose a region or explicitly record that the delivery region is unknown.")
        return self


class VerificationRecord(VerificationInput):
    checked_at: datetime


class PendingManualAmendment(BaseModel):
    document_id: UUID
    filename: str
    source_url: str | None
    observed_at: datetime


def official_host(url):
    try:
        address = urlsplit(url)
        if (address.scheme == "https" and address.hostname and not address.username
                and not address.password and address.port in {443, None} and url.isprintable()):
            return address.hostname.removeprefix("www.")
    except ValueError:
        pass
    return None


def reference_key(reference):
    if reference and re.fullmatch(r"GEM/[0-9]{4}/[BR]/[0-9]+", reference, re.I):
        return reference.upper()
    return reference


def read_verifications(connection, tender_id):
    return [VerificationRecord.model_validate(row) for row in connection.execute(text("""
        SELECT status,source_url,notes,region_key,consignee,buyer,official_reference,
            deadline_date,deadline_time,reviewed_document_id,checked_at
        FROM tender_verifications WHERE tender_id=:id ORDER BY id DESC LIMIT 50
    """), {"id": tender_id}).mappings()]


def read_pending_manual_amendments(connection, tender_id):
    return [PendingManualAmendment.model_validate(row) for row in connection.execute(text("""
        SELECT document_id,filename,source_url,observed_at FROM pending_manual_amendment_reviews
        WHERE tender_id=:id ORDER BY observed_at DESC,document_id
    """), {"id": tender_id}).mappings()]


@router.post("/tenders/{tender_id}/verification", response_model=VerificationRecord)
def record_verification(tender_id: UUID, submitted: VerificationInput):
    values = submitted.model_dump()
    values["official_reference"] = reference_key(submitted.official_reference)
    values["id"] = tender_id
    region_was_checked = "region_key" in submitted.model_fields_set
    deadline = (
        datetime.combine(submitted.deadline_date, submitted.deadline_time, IST)
        if submitted.deadline_date and submitted.deadline_time is not None else None
    )
    try:
        with database_engine().begin() as connection:
            tender = connection.execute(text("""
                SELECT t.id,s.url FROM tenders t JOIN sources s ON s.key=t.source_key
                WHERE t.id=:id FOR UPDATE OF t
            """), {"id": tender_id}).mappings().first()
            if not tender:
                raise HTTPException(404, "Tender record not found.")
            if submitted.reviewed_document_id and not connection.scalar(text("""
                SELECT EXISTS(SELECT FROM tender_documents WHERE id=:reviewed_document_id
                    AND tender_id=:id AND manual_amendment_at IS NOT NULL)
            """), values):
                raise HTTPException(422, "Choose a recognized amendment attached to this tender.")
            allowed_hosts = {official_host(url) for url in connection.execute(text("SELECT url FROM sources")).scalars()}
            allowed_hosts.update({"gem.gov.in","bidplus.gem.gov.in","eprocure.gov.in"})
            host = official_host(submitted.source_url)
            if host == UPLOAD_HOST and connection.scalar(text("""
                SELECT EXISTS(SELECT FROM verification_evidence WHERE tender_id=:id
                    AND field='amendment_attachment' AND value=:source_url)
            """), values):
                allowed_hosts.add(UPLOAD_HOST)
            if host is None or host not in allowed_hosts:
                raise HTTPException(422, "Use an HTTPS link on a registered official tender or institution portal.")
            if submitted.region_key and not connection.scalar(text("SELECT 1 FROM regions WHERE key=:key"),
                                                              {"key": submitted.region_key}):
                raise HTTPException(422, "Choose a supported delivery region.")
            row = connection.execute(text("""
                INSERT INTO tender_verifications(tender_id,status,source_url,notes,region_key,consignee,
                    buyer,official_reference,deadline_date,deadline_time,reviewed_document_id)
                VALUES (:id,:status,:source_url,:notes,:region_key,:consignee,:buyer,:official_reference,
                    :deadline_date,:deadline_time,:reviewed_document_id) RETURNING id,checked_at
            """), values).mappings().one()
            connection.execute(text("""
                UPDATE tenders SET procurement_status=:status, deadline=:deadline,
                    deadline_date=:deadline_date, deadline_verified=:verified,
                    auto_verification_conflict=false,
                    buyer=coalesce(:buyer,buyer),
                    consignee=CASE WHEN :region_was_checked THEN :consignee ELSE consignee END,
                    verified_reference=coalesce(:official_reference,verified_reference), verification_at=:checked_at
                WHERE id=:id
            """), {**values, "deadline": deadline, "verified": deadline is not None,
                   "checked_at": row["checked_at"], "region_was_checked": region_was_checked})
            if region_was_checked:
                connection.execute(text("""
                    DELETE FROM tender_regions WHERE tender_id=:id
                        AND (verification_id IS NOT NULL OR automatically_verified)
                """), {"id": tender_id})
            if submitted.region_key:
                connection.execute(text("""
                    INSERT INTO tender_regions(tender_id,region_key,evidence,evidence_url,verification_id)
                    VALUES (:id,:region_key,:evidence,:source_url,:verification_id)
                    ON CONFLICT (tender_id,region_key) DO NOTHING
                """), {**values, "evidence": f"{submitted.consignee}. {submitted.notes}", "verification_id": row["id"]})
            return VerificationRecord.model_validate({
                **values, "checked_at": row["checked_at"],
            })
    except IntegrityError:
        raise HTTPException(409, "This official bid reference may already belong to another record. Check both listings before counting it.") from None
    except SQLAlchemyError:
        raise HTTPException(503, "The official verification could not be saved.") from None
