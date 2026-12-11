"""Fields published by NIC procurement result tables."""

from datetime import datetime
import re
from zoneinfo import ZoneInfo

IST = ZoneInfo("Asia/Kolkata")
TENDER_LABEL = re.compile(r"\[(.+)\]\s*\[(.*)\]\s*\[([0-9]{4}_[A-Za-z0-9]+_[0-9]+_[0-9]+)\]")


def listed_datetime(value: str) -> str | None:
    try:
        return datetime.strptime(value, "%d-%b-%Y %I:%M %p").replace(tzinfo=IST).isoformat()
    except ValueError:
        return None
