"""Record an identity-matched submission window with its official provenance."""

from datetime import datetime
import re
from urllib.parse import urlsplit

from sqlalchemy import text


def record_submission_window(conn, tender, *, reference, opens_at, closes_at, observed_at, source_url, digest, location):
    expected = (tender["verified_reference"] or tender["official_id"]).casefold()
    source = urlsplit(source_url)
    times = (opens_at, closes_at, observed_at)
    if (not tender.get("automatic_record", True) or reference.casefold() != expected
            or tender["review_state"] == "excluded" or source.scheme != "https" or not source.hostname
            or source.username or source.password or source.fragment or not re.fullmatch(r"[a-f0-9]{64}", digest)
            or not all(isinstance(value, datetime) and value.utcoffset() is not None for value in times)
            or opens_at >= closes_at):
        return False
    result = conn.execute(text("""
        INSERT INTO tender_submission_windows(tender_id,source_url,observed_at,opens_at,closes_at,document_hash,evidence_location)
        VALUES (:tender,:url,:observed,:opens,:closes,:digest,:location)
        ON CONFLICT (tender_id,source_url,document_hash) DO UPDATE SET
            observed_at=greatest(tender_submission_windows.observed_at,EXCLUDED.observed_at)
        WHERE tender_submission_windows.opens_at=EXCLUDED.opens_at
          AND tender_submission_windows.closes_at=EXCLUDED.closes_at
    """), {"tender": tender["id"], "url": source_url, "observed": observed_at,
           "opens": opens_at, "closes": closes_at, "digest": digest, "location": location[:180]})
    return result.rowcount == 1
