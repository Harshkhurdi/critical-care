from dataclasses import dataclass

from psycopg import Connection
from typing import Protocol


@dataclass(frozen=True)
class PageSpec:
    key: str
    number: int
    url: str


@dataclass(frozen=True)
class FetchedPage:
    data: list[dict]
    byte_length: int
    content_fingerprint: str
    page: PageSpec | None = None
    followups: tuple[PageSpec, ...] = ()
    reported_results: int | None = None
    scope_limit: str | None = None


@dataclass(frozen=True)
class PersistedPage:
    candidates: int
    observation_count: int
    tender_ids: list[str]


class FetchError(Exception):
    def __init__(
        self,
        error_code: str,
        message: str,
        *,
        retry_after_seconds: int | None = None,
        http_status: int | None = None,
    ):
        super().__init__(message)
        self.error_code = error_code
        self.retry_after_seconds = retry_after_seconds
        self.http_status = http_status


class SourceAdapter(Protocol):
    parser_version: str

    def plan(self) -> list[PageSpec]: ...

    def fetch(self, page: PageSpec) -> FetchedPage: ...

    def persist(self, connection: Connection, result: FetchedPage) -> PersistedPage: ...
