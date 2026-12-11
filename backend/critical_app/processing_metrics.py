"""Record actual work without changing the outcome of an operational job."""

from contextlib import contextmanager
from contextvars import ContextVar
import logging
from time import perf_counter_ns

from sqlalchemy import text
from sqlalchemy.exc import SQLAlchemyError

from critical_app.database import database_engine

log = logging.getLogger(__name__)
current = ContextVar("processing_measurements", default=None)


@contextmanager
def measure(stage, byte_length=None):
    samples = current.get()
    measured = {"byte_length": byte_length, "success": True}
    if samples is None:
        yield measured
        return
    start = perf_counter_ns()
    try:
        yield measured
    except BaseException:
        measured["success"] = False
        raise
    finally:
        key = (stage, measured["success"])
        sample = samples.setdefault(key, {"calls": 0, "duration_ns": 0, "byte_length": None})
        sample["calls"] += 1
        sample["duration_ns"] += perf_counter_ns() - start
        if measured["byte_length"] is not None:
            sample["byte_length"] = (sample["byte_length"] or 0) + measured["byte_length"]


@contextmanager
def measure_job(job_kind, job_id, source_key, attempt):
    samples = {}
    token = current.set(samples)
    try:
        yield
    finally:
        current.reset(token)
        if samples:
            rows = [{"job_kind": job_kind, "job_id": str(job_id), "source_key": source_key,
                     "attempt": attempt, "stage": stage, "success": success, "calls": sample["calls"],
                     "duration": sample["duration_ns"] // 1000, "bytes": sample["byte_length"]}
                    for (stage, success), sample in samples.items()]
            try:
                with database_engine().begin() as conn:
                    conn.execute(text("SELECT pg_advisory_xact_lock(712054307)"))
                    conn.execute(text("""INSERT INTO processing_measurements
                        (job_kind,job_id,source_key,stage,attempt,success,calls,duration_us,byte_length)
                        VALUES (:job_kind,:job_id,:source_key,:stage,:attempt,:success,:calls,:duration,:bytes)"""), rows)
                    conn.execute(text("""DELETE FROM processing_measurements WHERE measured_at<now()-interval '30 days'
                        OR id <= (SELECT id FROM processing_measurements ORDER BY id DESC OFFSET 50000 LIMIT 1)"""))
            except SQLAlchemyError:
                log.warning("Could not save processing measurements for %s %s.", job_kind, job_id)
