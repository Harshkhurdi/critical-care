"""Import a locally saved copy of the official AIIMS Jammu tender listing."""

import argparse
from datetime import datetime
from hashlib import sha256
from html.parser import HTMLParser
import json
from pathlib import Path
import re
from urllib.parse import urljoin, urlparse
from zoneinfo import ZoneInfo

from psycopg.types.json import Jsonb

from source_catalog import LISTING_URL, connect, seed

SOURCE = "aiims-jammu"
IST = ZoneInfo("Asia/Kolkata")
PATTERNS = {
    "VENTILATORS": r"\bventilators?\b",
    "DEFIBRILLATORS": r"\bdefibrillators?\b",
    "PATIENT_MONITORS": r"\b(?:multi[ -]?parameter|patient|bedside|high[ -]end) monitors?\b|\bICU monitoring\b",
    "C_ARM": r"\bc[ -]arms?\b",
    "INFUSION_PUMPS": r"\b(?:syringe|infusion) pumps?\b",
}


class NoticeTable(HTMLParser):
    def __init__(self):
        super().__init__(convert_charrefs=True)
        self.in_table = False
        self.rows = []
        self.row = None
        self.cell = None
        self.link = None

    def handle_starttag(self, tag, attrs):
        attributes = dict(attrs)
        if tag == "table" and attributes.get("id") == "tablepress-2":
            self.in_table = True
        if not self.in_table:
            return
        if tag == "tr":
            self.row = []
        if tag in {"td", "th"} and self.row is not None:
            self.cell = {"text": [], "links": []}
        if tag == "a" and self.cell is not None:
            self.link = {"url": attributes.get("href", ""), "text": []}

    def handle_data(self, data):
        if self.cell is not None:
            self.cell["text"].append(data)
        if self.link is not None:
            self.link["text"].append(data)

    def handle_endtag(self, tag):
        if not self.in_table:
            return
        if tag == "a" and self.link is not None and self.cell is not None:
            self.cell["links"].append({
                "url": self.link["url"], "label": " ".join("".join(self.link["text"]).split()),
            })
            self.link = None
        elif tag in {"td", "th"} and self.cell is not None and self.row is not None:
            self.cell["text"] = " ".join("".join(self.cell["text"]).split())
            self.row.append(self.cell)
            self.cell = None
            self.link = None
        elif tag == "tr" and self.row is not None:
            self.rows.append(self.row)
            self.row = None
        elif tag == "table":
            self.in_table = False


def official_download(link):
    parsed = urlparse(urljoin(LISTING_URL, link))
    if (
        parsed.scheme != "https"
        or parsed.netloc not in {"www.aiimsjammu.edu.in", "aiimsjammu.edu.in"}
        or not parsed.path.startswith("/wp-content/uploads/")
    ):
        raise ValueError(f"Unexpected notice download target: {link}")
    return parsed.geturl()


def parse_notices(html):
    table = NoticeTable()
    table.feed(html)
    if not table.rows or [cell["text"] for cell in table.rows[0]] != [
        "Upload Date", "Title of Tender", "Download",
    ]:
        raise ValueError("The expected AIIMS Jammu tender table was missing or changed.")
    notices = []
    for row in table.rows[1:]:
        if row and row[0]["text"].casefold() == "previous tenders":
            continue
        if len(row) != 3 or not row[1]["text"] or len(row[2]["links"]) != 1:
            raise ValueError("An AIIMS Jammu tender row is missing an expected field.")
        date = datetime.strptime(row[0]["text"], "%d.%m.%Y").replace(tzinfo=IST)
        notices.append({
            "date": date.isoformat(),
            "title": row[1]["text"],
            "linked_notices": row[1]["links"],
            "url": official_download(row[2]["links"][0]["url"]),
        })
    if not notices:
        raise ValueError("The capture contains no dated notices. Check the source independently.")
    return notices


def record_candidate(connection, notice, matching_categories):
    url = notice["url"]
    # A filename is a provisional listing identifier until the notice is examined.
    official_id = urlparse(url).path.rsplit("/", 1)[-1]
    tender_id = connection.execute(
        """
        INSERT INTO tenders (identity_namespace, official_id, title, source_key, url, published)
        VALUES (%s, %s, %s, %s, %s, %s)
        ON CONFLICT (identity_namespace, official_id) DO UPDATE
        SET title = EXCLUDED.title, url = EXCLUDED.url, published = EXCLUDED.published
        RETURNING id
        """,
        (SOURCE, official_id, notice["title"], SOURCE, url, notice["date"]),
    ).fetchone()[0]
    for category in matching_categories:
        connection.execute(
            """
            INSERT INTO tender_items (tender_id, item_key, description, category_key, classification, evidence, evidence_url)
            VALUES (%s, %s, %s, %s, 'review', %s, %s)
            ON CONFLICT (tender_id, item_key) DO NOTHING
            """,
            (
                tender_id, f"listing:{category}", notice["title"], category,
                "Official listing title only. Verify the purchased item in the source documents.", LISTING_URL,
            ),
        )
    return tender_id


def save_capture(connection, notices):
    seed(connection)
    candidates = set()
    for notice in notices:
        matching = [
            category
            for category, pattern in PATTERNS.items()
            if re.search(pattern, notice["title"], re.IGNORECASE)
        ]
        tender_id = record_candidate(connection, notice, matching) if matching else None
        if tender_id:
            candidates.add(tender_id)
        content_hash = sha256(json.dumps(notice, sort_keys=True).encode()).hexdigest()
        connection.execute(
            """
            INSERT INTO source_observations (source_key, listing_url, observation_key, payload, content_hash, tender_id)
            VALUES (%s, %s, %s, %s, %s, %s)
            ON CONFLICT (source_key, observation_key, content_hash) DO NOTHING
            """,
            (SOURCE, LISTING_URL, notice["url"], Jsonb(notice), content_hash, tender_id),
        )
    connection.execute(
        "UPDATE sources SET status = 'partial', detail = %s WHERE key = %s",
        (
            f"Imported {len(notices)} dated notices from the current listing. "
            f"{len(candidates)} equipment candidates await document and deadline verification. "
            "Historical archive and automated scans are pending.",
            SOURCE,
        ),
    )
    return len(candidates)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("capture", type=Path, help="HTML saved from the official current-tenders URL")
    args = parser.parse_args()
    notices = parse_notices(args.capture.read_text(encoding="utf-8"))
    with connect() as connection:
        candidates = save_capture(connection, notices)
    print(f"Stored provenance for {len(notices)} notices and {candidates} distinct review candidates.")


if __name__ == "__main__":
    main()
