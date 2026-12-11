"""Opt-in local scan scheduling. Selecting and consuming a due slot is one transaction."""
from contextlib import contextmanager
from datetime import datetime, time, timedelta
from typing import Literal
from zoneinfo import ZoneInfo

import psycopg
from fastapi import APIRouter, HTTPException, Request
from psycopg.rows import dict_row
from pydantic import BaseModel, Field
from sqlalchemy.exc import SQLAlchemyError

from critical_app.scans import ScanConflict, event, mode_plans, start_scan, transaction

router = APIRouter(prefix='/scans/schedule')
SCHEDULE_ZONE = ZoneInfo('Asia/Kolkata')


class ScheduleSettings(BaseModel):
    frequency: Literal['off','daily','weekly']
    mode: Literal['quick','deep']
    local_time: str = Field(pattern=r'^(?:[01][0-9]|2[0-3]):[0-5][0-9]$')
    weekday: int = Field(ge=0, le=6)


def next_due(frequency, clock_time, weekday, now):
    if frequency == 'off':
        return None
    local_now = now.astimezone(SCHEDULE_ZONE)
    target_date = local_now.date()
    if frequency == 'weekly':
        target_date += timedelta(days=(weekday-target_date.weekday()) % 7)
    due = datetime.combine(target_date, clock_time, SCHEDULE_ZONE)
    if due <= local_now:
        due += timedelta(days=7 if frequency=='weekly' else 1)
    return due


def report(conn):
    with conn.cursor(row_factory=dict_row) as cur:
        row = cur.execute("""SELECT frequency,mode,local_time,weekday,next_due_at,last_enqueued_at,
            coalesce(frequency<>'off' AND next_due_at<=clock_timestamp(),false) AS due_waiting
            FROM local_scan_schedule WHERE id""").fetchone()
    return {**row, 'local_time':row['local_time'].strftime('%H:%M'), 'timezone':SCHEDULE_ZONE.key}


@contextmanager
def settings_transaction():
    try:
        with transaction() as conn:
            yield conn
    except (psycopg.Error, SQLAlchemyError, ValueError):
        raise HTTPException(503, 'Local schedule storage is unavailable. Check database readiness.') from None


@router.get('')
def schedule_settings():
    with settings_transaction() as conn:
        return report(conn)


@router.put('')
def update_schedule(settings: ScheduleSettings, request: Request):
    if request.headers.get('content-type', '').partition(';')[0].strip().lower() != 'application/json':
        raise HTTPException(415, 'Schedule settings require a JSON request.')
    with settings_transaction() as conn:
        with conn.cursor(row_factory=dict_row) as cur:
            row = cur.execute('SELECT *,clock_timestamp() AS clock FROM local_scan_schedule WHERE id FOR UPDATE').fetchone()
        if settings.frequency != 'off' and not mode_plans(conn, settings.mode):
            raise HTTPException(409, 'No supported source pages are available for this scan mode.')
        clock_time = time.fromisoformat(settings.local_time)
        changed = (settings.frequency != row['frequency'] or clock_time != row['local_time']
                   or settings.frequency=='weekly' and settings.weekday!=row['weekday'])
        due = next_due(settings.frequency,clock_time,settings.weekday,row['clock']) if changed else row['next_due_at']
        conn.execute('''UPDATE local_scan_schedule SET frequency=%s,mode=%s,local_time=%s,weekday=%s,next_due_at=%s
                        WHERE id''', (settings.frequency,settings.mode,clock_time,settings.weekday,due))
        return report(conn)


def enqueue_due_scan():
    with transaction() as conn, conn.cursor(row_factory=dict_row) as cur:
        schedule = cur.execute('''SELECT * FROM local_scan_schedule WHERE next_due_at<=clock_timestamp()
                                  FOR UPDATE SKIP LOCKED''').fetchone()
        if schedule is None:
            return None
        try:
            scan_id = start_scan(conn, schedule['mode'])
        except ScanConflict:
            # Preserve the overdue slot while another run is active or no adapter has eligible work.
            return None
        now, = conn.execute('SELECT clock_timestamp()').fetchone()
        due = next_due(schedule['frequency'],schedule['local_time'],schedule['weekday'],now)
        conn.execute('UPDATE local_scan_schedule SET last_enqueued_at=%s,next_due_at=%s WHERE id', (now,due))
        event(conn,scan_id,'scheduled_scan',f"Enqueued the {schedule['frequency']} {schedule['mode']} scan due "
              f"{schedule['next_due_at'].astimezone(SCHEDULE_ZONE):%Y-%m-%d %H:%M %Z}.")
        return scan_id
