from contextlib import asynccontextmanager, contextmanager
from typing import Literal
from uuid import UUID

import psycopg
from fastapi import Depends, FastAPI, HTTPException, Query, Request
from pydantic import BaseModel, Field, model_validator
from fastapi.responses import JSONResponse
from fastapi.middleware.cors import CORSMiddleware
from sqlalchemy.exc import SQLAlchemyError
from starlette.middleware.trustedhost import TrustedHostMiddleware

from critical_app.database import database_engine
from critical_app.auto_verify import router as auto_verify_router
from critical_app.attachments import router as attachments_router
from critical_app.canary_health import router as canary_health_router
from critical_app.documents import router as documents_router
from critical_app.operations import router as operations_router
from critical_app.evidence import router as evidence_router
from critical_app.insights import router as insights_router
from critical_app.loopback import LOCAL_ORIGINS, WEB_ORIGINS
from critical_app.coverage_matrix import router as coverage_matrix_router
from critical_app.scans import (ScanConflict, ScanMissing, assistance_action, assistance_tasks, mode_options,
                                read_scan, regional_scan_plan, scan_action, scan_history, scan_report, start_scan, transaction)
from critical_app.overview import Overview, read_overview
from critical_app.overview_summary import OverviewSummary, read_overview_summary
from critical_app.portal_holds import router as portal_holds_router
from critical_app.readiness import Health, health_report, schema_ready
from critical_app.register import router as register_router
from critical_app.scan_planning import router as scan_planning_router, scan_plan_key
from critical_app.scan_schedule import router as schedule_router
from critical_app.standalone_import import router as standalone_import_router
from critical_app.verification import router as verification_router


@asynccontextmanager
async def lifespan(app: FastAPI):
    yield
    if database_engine.cache_info().currsize:
        database_engine().dispose()
        database_engine.cache_clear()


app = FastAPI(title="CriticalCare Tender Intelligence", version="0.1.0", lifespan=lifespan)
app.include_router(evidence_router)
app.include_router(documents_router)
app.include_router(operations_router)
app.include_router(verification_router)
app.include_router(auto_verify_router)
app.include_router(attachments_router)
app.include_router(insights_router)
app.include_router(coverage_matrix_router)
app.include_router(canary_health_router)
app.include_router(register_router)
app.include_router(schedule_router)
app.include_router(standalone_import_router)
app.include_router(portal_holds_router)
app.include_router(scan_planning_router)
app.add_middleware(TrustedHostMiddleware, allowed_hosts=["localhost", "127.0.0.1"])
app.add_middleware(CORSMiddleware, allow_origins=WEB_ORIGINS,
                   allow_methods=["GET", "POST", "PUT"], allow_headers=["Content-Type"])


@app.get("/health", response_model=Health)
def health() -> Health:
    return health_report()


@app.get("/overview", response_model=Overview)
def overview() -> Overview:
    try:
        with database_engine().connect() as conn:
            with conn.begin():
                # Migration compatibility must be checked even when a stale table is readable.
                conn.exec_driver_sql("SET TRANSACTION ISOLATION LEVEL REPEATABLE READ, READ ONLY")
                if not schema_ready(conn):
                    raise HTTPException(503, "Database migrations are incomplete. Run local setup.")
                return read_overview(conn)
    except (ValueError, SQLAlchemyError):
        raise HTTPException(503, "Saved records are unavailable. Check /health for connection and migration diagnostics.") from None


@app.get("/overview/summary", response_model=OverviewSummary)
def overview_summary() -> OverviewSummary:
    try:
        with database_engine().connect() as conn:
            with conn.begin():
                conn.exec_driver_sql("SET TRANSACTION ISOLATION LEVEL REPEATABLE READ, READ ONLY")
                if not schema_ready(conn):
                    raise HTTPException(503, "Database migrations are incomplete. Run local setup.")
                return read_overview_summary(conn)
    except (ValueError, SQLAlchemyError):
        raise HTTPException(503, "Saved records are unavailable. Check /health for connection and migration diagnostics.") from None


class NewScan(BaseModel):
    mode: Literal['quick','deep','comprehensive','verify']
    regions: list[Literal['punjab','chandigarh','himachal-pradesh','jammu-and-kashmir','haryana','uttarakhand']] | None = Field(
        default=None, min_length=1, max_length=6,
    )
    plan_key: str | None = Field(default=None, pattern=r'^[0-9a-f]{64}$')

    @model_validator(mode='after')
    def validate_regions(self):
        if self.regions and self.mode != 'comprehensive':
            raise ValueError('Select Comprehensive Deep for a regional scan.')
        return self


class ScanAction(BaseModel):
    action: Literal['pause','resume','cancel','retry_failed','resume_source','retry_source','reconcile_source','rescan_source']
    source_key: str | None = None


@app.middleware('http')
async def local_mutation_guard(request: Request, call_next):
    if request.method in ('GET','HEAD','OPTIONS'):
        return await call_next(request)
    origin = request.headers.get('origin')
    site = request.headers.get('sec-fetch-site')
    if (origin and origin not in LOCAL_ORIGINS) or site == 'cross-site':
        return JSONResponse(status_code=403, content={'detail':'Only the local application may change saved data.'})
    return await call_next(request)


def require_local_json(request: Request):
    if request.headers.get('content-type', '').split(';')[0].strip().lower() != 'application/json':
        raise HTTPException(415, 'Scan controls require a JSON request.')


@contextmanager
def scan_db(*, snapshot=False):
    try:
        with transaction(snapshot=snapshot) as conn:
            yield conn
    except ScanConflict as error:
        raise HTTPException(409, str(error)) from None
    except ScanMissing as error:
        raise HTTPException(404, str(error)) from None
    except (ValueError, psycopg.Error, SQLAlchemyError):
        raise HTTPException(503, 'Scan storage unavailable. Check the database and migration status in /health.') from None


@app.get('/scans/latest')
def latest_scan():
    with scan_db(snapshot=True) as conn:
        return {**read_scan(conn), 'modes': mode_options(conn)}


@app.post('/scans', dependencies=[Depends(require_local_json)])
def create_scan(body: NewScan):
    with scan_db() as conn:
        plan = regional_scan_plan(conn, body.regions) if body.regions else None
        if body.plan_key:
            from critical_app.scans import mode_plans
            plan = mode_plans(conn, body.mode) if plan is None else plan
            if body.plan_key != scan_plan_key(body.mode, body.regions or (), plan):
                raise ScanConflict("The scan plan changed. Refresh the preview before starting.")
        scan_id = start_scan(conn, body.mode, page_plan=plan)
        return {**read_scan(conn, scan_id), 'modes': mode_options(conn)}


@app.post('/scans/{scan_id}/actions', dependencies=[Depends(require_local_json)])
def change_scan(scan_id: UUID, body: ScanAction):
    with scan_db() as conn:
        effective_id = scan_action(conn, scan_id, body.action, body.source_key) or scan_id
        return {**read_scan(conn, effective_id), 'modes': mode_options(conn)}


@app.get('/scans/history')
def recent_scans(limit: int = Query(25, ge=1, le=200)):
    with scan_db(snapshot=True) as conn:
        return scan_history(conn, limit)


@app.get('/scans/{scan_id}/report')
def report(scan_id: UUID):
    with scan_db(snapshot=True) as conn:
        return scan_report(conn, scan_id)


@app.get('/assistance')
def manual_tasks():
    with scan_db(snapshot=True) as conn:
        return assistance_tasks(conn)


class ManualTaskAction(BaseModel):
    action: Literal['defer','resolve','reopen']


@app.post('/assistance/{task_id}/actions', dependencies=[Depends(require_local_json)])
def update_manual_task(task_id: UUID, body: ManualTaskAction):
    with scan_db() as conn:
        return assistance_action(conn, task_id, body.action)
