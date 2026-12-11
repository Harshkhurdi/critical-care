"""Reconcile exact published GeM Global clocks without treating the listing as an amendment."""

from datetime import datetime
from zoneinfo import ZoneInfo


IST = ZoneInfo("Asia/Kolkata")


def gte_deadline_conflicts(reported_end, official_end, official_date):
    if not reported_end:
        return False
    try:
        listed = datetime.strptime(reported_end, "%Y-%m-%d %H:%M IST").replace(tzinfo=IST)
    except ValueError:
        return True
    if official_end is not None:
        return listed != official_end.replace(second=0, microsecond=0)
    return official_date is not None and listed.date() != official_date
