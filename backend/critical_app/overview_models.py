"""Response models shared by the local dashboard and tender register."""

from datetime import date, datetime
from hashlib import sha256
import json
from uuid import UUID

from pydantic import BaseModel, Field, computed_field


class Counts(BaseModel):
    active: int
    closing_24h: int
    closing_3: int
    closing_7: int
    closing_14: int
    review: int


class Bucket(BaseModel):
    key: str
    label: str
    active: int
    candidates: int = 0
    confirmed: int = 0
    target_region_confirmed: int = 0


class Source(BaseModel):
    key: str
    name: str
    region: str | None
    url: str
    status: str
    detail: str


class TenderDimensions(BaseModel):
    equipment: str
    geography: str
    lifecycle: str
    workflow: str
    legal: str


class Tender(BaseModel):
    key: UUID
    id: str
    title: str
    source: str
    published: datetime | None
    deadline: datetime | None
    submission_opens_at: datetime | None = None
    submission_closes_at: datetime | None = None
    submission_window_checked_at: datetime | None = None
    submission_window_url: str | None = None
    procurement_stage: str | None = None
    gte_reported_closing: str | None = None
    original_closing_under_review: datetime | date | None = None
    url: str
    region: str | None
    category: str | None
    status: str
    review_state: str
    evaluated_at: datetime
    official_status: str
    official_status_observed_at: datetime | None
    effective_procurement_status: str
    status_freshness: str
    legal_holds: list[str]
    primary_disposition: str
    dimensions: TenderDimensions
    secondary_badges: list[str]
    listing_reference_only: bool
    synthesized_title: bool
    deadline_date: date | None
    buyer: str | None
    institution: str | None
    checked: datetime | None
    buckets: list[str]
    equipment_verification: str
    geography_verification: str
    deadline_verification: str
    verification_reasons: list[str]
    active_gaps: list[str] = Field(default_factory=list)
    reported_deadline_date: date | None
    quantity: int | None
    recently_discovered: bool
    recently_extended: bool
    confirmed_relevant: bool
    confirmed_equipment: bool
    target_region_confirmed: bool
    candidate_category_keys: list[str]
    confirmed_category_keys: list[str]
    region_keys: list[str]
    recorded_region: str | None
    verified_equipment_regions: dict[str, list[str]]
    regional_quantities: list[dict]
    closing_3: bool
    closing_24h: bool = False
    closing_7: bool
    closing_14: bool
    material_review: bool = False
    review_under: UUID | None = None

    @computed_field
    @property
    def snapshot_token(self) -> str:
        # Protect filtered exports from silently changing after the register was rendered.
        fields = self.model_dump(mode="json", exclude={"snapshot_token"})
        return sha256(json.dumps(fields, sort_keys=True).encode()).hexdigest()


class Coverage(BaseModel):
    observed_sources: int
    source_failures: int
    captcha_required: int
    newly_discovered: int
    recently_extended: int
    material_review: int = 0
    last_successful_scan: datetime | None = None
    last_official_verification: datetime | None = None
    scan_schedule: str = "off"


class Overview(BaseModel):
    evaluated_at: datetime
    counts: Counts
    categories: list[Bucket]
    regions: list[Bucket]
    sources: list[Source]
    tenders: list[Tender]
    coverage: Coverage
    buckets: dict[str, int]
    disposition_counts: dict[str, int]
    procurement_status_counts: dict[str, int]
    confirmed_relevant: int
    confirmed_equipment: int
    target_region_confirmed: int
