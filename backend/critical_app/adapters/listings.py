"""Persist factual observations and unverified equipment candidates."""

from hashlib import sha256
import json
import re
from typing import Callable
from urllib.parse import urlsplit, urlunsplit

from psycopg import Connection
from psycopg.types.json import Jsonb
from psycopg.rows import tuple_row

from critical_app.processing_metrics import measure

from .public_http import HTML_LIMIT, check_robots, has_captcha, public_get
from .types import FetchedPage, FetchError, PageSpec, PersistedPage

CATEGORIES = {
    "VENTILATORS": ("Ventilators", r"\bventilators?\b"),
    "DEFIBRILLATORS": ("Defibrillators", r"\bdefibrillators?\b|\bAEDs?\b"),
    "PATIENT_MONITORS": (
        "Multiparameter patient monitors",
        r"\b(?:multi[ -]?(?:parameter|para)(?: patient)?|patient|bedside|ICU|vital signs) monitors?\b"
        r"|\bpatient monitoring systems?\b|\bICU monitoring\b",
    ),
    "C_ARM": ("C-arm imaging systems", r"\bc[ -]arms?\b"),
    "INFUSION_PUMPS": ("Syringe and infusion pumps", r"\b(?:syringe|infusion) pumps?\b"),
}
GEM_ISSUER_REFERENCE = re.compile(r"GEM/[0-9]{4}/[BR]/[0-9]{1,18}", re.I)
NIC_ISSUER_REFERENCE = re.compile(r"(?<![\w-])[0-9]{4}_[A-Z][A-Z0-9]{1,12}_[0-9]{3,12}_[0-9]{1,3}(?![\w-])", re.I)
JAMMU_PROCUREMENT_PUBLISHERS = ("gmc-kathua", "gmc-anantnag", "gmc-srinagar", "gmc-baramulla", "nhm-jk")
HIMALAYAN_PROCUREMENT_PUBLISHERS = ("rpgmc-tanda", "hnbumu")
GEM_ID_PUBLISHERS = (
    "gem", "gem-global", "aiims-bilaspur", "hll", "icmr", "hites", "aiims-jammu",
    "gmc-almora", *JAMMU_PROCUREMENT_PUBLISHERS, *HIMALAYAN_PROCUREMENT_PUBLISHERS,
)
NIC_PUBLICATIONS = {
    "central-jammu": ("cppp", "cppp-epublish", "jk-etenders", "aiims-jammu", *JAMMU_PROCUREMENT_PUBLISHERS),
    "uttarakhand": ("uttarakhand-etenders", "gmc-almora"),
}
NIC_REALMS = {source: name for name, members in NIC_PUBLICATIONS.items() for source in members}
INSTITUTIONAL_LEGAL_PUBLISHERS = (
    "aiims-jammu", "gmc-almora", "hll", *JAMMU_PROCUREMENT_PUBLISHERS, *HIMALAYAN_PROCUREMENT_PUBLISHERS,
)

INSTITUTION_EXCLUSION = re.compile(
    r"(?:aiims|all india institute of medical sciences).{0,90}(?:jammu|vijaypur)"
    r"|(?:jammu|vijaypur).{0,40}(?:aiims|all india institute of medical sciences)", re.I,
)


def excluded_institution(value):
    return bool(INSTITUTION_EXCLUSION.search(value))


@measure("item_classification")
def matches_for(title: str) -> list[str]:
    return [key for key, (_, pattern) in CATEGORIES.items() if re.search(pattern, title, re.IGNORECASE)]


def stable_hash(*identity: str) -> str:
    return sha256(json.dumps(identity, ensure_ascii=False).encode()).hexdigest()


def find_gem_issuer_record(cursor, reference):
    reference = reference.upper()
    namespace = "gem:issuer-id:" + reference
    cursor.execute("SELECT pg_advisory_xact_lock(hashtextextended(%s,101))", (namespace,))
    row = cursor.execute("""
        SELECT id FROM tenders WHERE source_key=ANY(%s)
          AND ((source_key=ANY(%s) AND upper(official_id)=%s) OR verified_reference=%s)
        ORDER BY (verified_reference=%s) DESC NULLS LAST,(source_key='gem') DESC,first_seen,id LIMIT 1
    """, ([*GEM_ID_PUBLISHERS, "aiims-rishikesh"], list(GEM_ID_PUBLISHERS),
           reference, reference, reference)).fetchone()
    return namespace, row


def find_nic_issuer_record(cursor, reference, source):
    reference = reference.upper()
    realm = NIC_REALMS[source]
    namespace = ("nic:issuer-id:" if realm == "central-jammu" else "nic:uttarakhand:issuer-id:") + reference
    cursor.execute("SELECT pg_advisory_xact_lock(hashtextextended(%s,101))", (namespace,))
    row = cursor.execute("""
        SELECT id FROM tenders WHERE source_key=ANY(%s) AND
          (upper(official_id)=%s OR upper(verified_reference)=%s)
        ORDER BY (source_key='aiims-jammu'),first_seen,id LIMIT 1
    """, (list(NIC_PUBLICATIONS[realm]), reference, reference)).fetchone()
    return namespace, row


def bind_institutional_amendments(cursor, tender_id, reference, source):
    if not reference:
        return
    if GEM_ISSUER_REFERENCE.fullmatch(reference):
        publishers = INSTITUTIONAL_LEGAL_PUBLISHERS
    elif source in NIC_REALMS and NIC_ISSUER_REFERENCE.fullmatch(reference):
        publishers = set(NIC_PUBLICATIONS[NIC_REALMS[source]]).intersection(INSTITUTIONAL_LEGAL_PUBLISHERS)
    elif source == "aiims-jammu":
        publishers = (source,)
    else:
        return
    cursor.execute("""
        UPDATE source_observations
        SET tender_id=%s,reappeared_at=transaction_timestamp(),legal_change_at=clock_timestamp()
        WHERE source_key=ANY(%s) AND tender_id IS NULL AND payload->>'kind'='supplemental'
          AND (source_key='aiims-jammu' OR payload->>'legal_notice'='true')
          AND upper(payload->>'reference')=%s
    """, (tender_id, list(publishers), reference.upper()))


def find_institutional_amendment_owner(cursor, source, reference):
    row = None
    if GEM_ISSUER_REFERENCE.fullmatch(reference or ""):
        _, row = find_gem_issuer_record(cursor, reference)
    elif source in NIC_REALMS and NIC_ISSUER_REFERENCE.fullmatch(reference or ""):
        _, row = find_nic_issuer_record(cursor, reference, source)
    return row[0] if row else None


class ListingAdapter:
    def __init__(
        self,
        source: str,
        pages: tuple[PageSpec, ...],
        parser: Callable[[str, PageSpec], list[dict]],
        parser_version: str,
        scope: str,
    ):
        self.source = source
        self.pages = pages
        self.parser = parser
        self.parser_version = parser_version
        self.scope = scope

    def plan(self) -> list[PageSpec]:
        return list(self.pages)

    def accepts_page(self, page: PageSpec | None) -> bool:
        return page in self.pages

    def fetch(self, page: PageSpec) -> FetchedPage:
        if not self.accepts_page(page):
            raise FetchError("UNSUPPORTED_PAGE", "The requested page is outside the verified listing.")
        parsed_url = urlsplit(page.url)
        robots_url = urlunsplit((parsed_url.scheme, parsed_url.netloc, "/robots.txt", "", ""))
        check_robots(page.url, robots_url)
        body = public_get(page.url, content_type="text/html", limit=HTML_LIMIT)
        try:
            with measure("listing_parsing", len(body)):
                html = body.decode("utf-8-sig")
                notices = self.parser(html, page)
                followups = self.listing_followups(html, page)
        except ValueError:
            if has_captcha(body.decode("utf-8", errors="replace")):
                raise FetchError("CAPTCHA_REQUIRED", "The source explicitly requested a CAPTCHA.") from None
            raise FetchError("PARSE_ERROR", "The source no longer matches the expected listing.") from None
        return FetchedPage(notices, len(body), sha256(body).hexdigest(), page, followups)

    def listing_followups(self, html: str, page: PageSpec) -> tuple[PageSpec, ...]:
        return ()

    def persist(self, connection: Connection, result: FetchedPage) -> PersistedPage:
        if not self.accepts_page(result.page):
            raise ValueError("The observation does not belong to this adapter.")
        candidate_ids = set()
        observed_snapshots = set()
        with connection.cursor(row_factory=tuple_row) as cursor:
            for notice in result.data:
                tender_id = None
                legal_notice = self.source in INSTITUTIONAL_LEGAL_PUBLISHERS and bool(notice.get("legal_notice"))
                if notice["categories"] or notice.get("potential_medical") is True:
                    tender_id = self.record_candidate(cursor, notice, result.page.url)
                    candidate_ids.add(str(tender_id))
                    bind_institutional_amendments(cursor, tender_id, notice.get("reference"), self.source)
                elif legal_notice:
                    tender_id = find_institutional_amendment_owner(cursor, self.source, notice.get("reference"))
                    if tender_id:
                        candidate_ids.add(str(tender_id))
                content = Jsonb(notice)
                digest = stable_hash(result.page.url, json.dumps(notice, sort_keys=True))
                cursor.execute(
                    """
                    INSERT INTO source_observations AS observed
                        (source_key, listing_url, observation_key, payload, content_hash, tender_id, legal_change_at)
                    VALUES (%s, %s, %s, %s, %s, %s, CASE WHEN %s THEN clock_timestamp() END)
                    ON CONFLICT (source_key, observation_key, content_hash) DO UPDATE
                    SET reappeared_at=transaction_timestamp()
                    WHERE observed.source_key IN (
                            'gem', 'gem-global', 'aiims-bilaspur', 'aiims-rishikesh', 'uhsr-rohtak', 'igmc-shimla', 'hll', 'icmr', 'hites'
                        ) AND observed.tender_id IS NOT NULL
                        AND observed.content_hash IS DISTINCT FROM (
                            SELECT latest.content_hash FROM source_observations latest
                            WHERE latest.source_key=observed.source_key AND latest.observation_key=observed.observation_key
                            ORDER BY coalesce(latest.reappeared_at,latest.observed_at) DESC,latest.id DESC LIMIT 1
                        )
                    """,
                    (self.source, result.page.url, notice["key"], content, digest, tender_id, bool(legal_notice and tender_id)),
                )
                if legal_notice and tender_id:
                    bind_institutional_amendments(cursor, tender_id, notice["reference"], self.source)
                observed_snapshots.add((notice["key"], digest))
            cursor.execute("UPDATE sources SET status = 'partial', detail = %s WHERE key = %s", (self.scope, self.source))
        return PersistedPage(len(candidate_ids), len(observed_snapshots), sorted(candidate_ids))

    def record_candidate(self, cursor, notice: dict, listing_url: str):
        description = " / ".join(CATEGORIES[key][0] for key in notice["categories"]) or "Medical equipment package"
        official_id = notice["reference"] or notice["key"][:16]
        title = f"{description} · {official_id}"
        namespace = f"{self.source}:{notice['key']}"
        row = None
        if self.source in GEM_ID_PUBLISHERS and GEM_ISSUER_REFERENCE.fullmatch(official_id):
            official_id = official_id.upper()
            namespace, row = find_gem_issuer_record(cursor, official_id)
        elif self.source in NIC_REALMS and NIC_ISSUER_REFERENCE.fullmatch(official_id):
            official_id = official_id.upper()
            namespace, row = find_nic_issuer_record(cursor, official_id, self.source)
        if row is None:
            cursor.execute(
                """
                INSERT INTO tenders (identity_namespace, official_id, title, source_key, url)
                VALUES (%s, %s, %s, %s, %s)
                ON CONFLICT (identity_namespace, official_id) DO NOTHING
                RETURNING id
                """,
                (namespace, official_id, title, self.source, notice["url"]),
            )
            row = cursor.fetchone()
            if row is None:
                cursor.execute(
                    "SELECT id FROM tenders WHERE identity_namespace = %s AND official_id = %s",
                    (namespace, official_id),
                )
                row = cursor.fetchone()
        tender_id = row[0]
        for category in notice["categories"]:
            cursor.execute(
                """
                INSERT INTO tender_items
                    (tender_id, item_key, description, category_key, classification, evidence, evidence_url)
                VALUES (%s, %s, %s, %s, 'review', %s, %s)
                ON CONFLICT (tender_id, item_key) DO NOTHING
                """,
                (
                    tender_id, f"listing:{category}", CATEGORIES[category][0], category,
                    "Equipment category suggested by the official listing title. Verify it in the notice.",
                    listing_url,
                ),
            )
        return tender_id
