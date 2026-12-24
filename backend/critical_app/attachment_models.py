"""Inputs accepted by the attachment review API."""

from typing import Literal
from uuid import UUID

from pydantic import BaseModel, Field


class AttachmentAction(BaseModel):
    action: Literal["inventory", "inventory_additional", "process", "resume", "retry_failed", "recover_supported",
                    "run_local_ocr", "reprocess_extracted_manual", "deduplicate"]


class AttachmentReview(BaseModel):
    action: Literal["confirm_match", "mark_duplicate", "mark_irrelevant", "keep_unresolved", "reprocess_unread", "retry_retrieval"]
    note: str = Field(default="", max_length=1000)
    parent_document_id: UUID | None = None
