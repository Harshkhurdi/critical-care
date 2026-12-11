"""HLL's public tender register and first-party bid documents for regional equipment packages."""

from dataclasses import replace
from hashlib import sha256
from html.parser import HTMLParser
import re

from .institutional import InstitutionalListingAdapter
from .institutional_candidates import NON_ACQUISITION, SUPPLEMENTAL, equipment_signals
from .listings import excluded_institution, stable_hash
from .public_http import HTML_LIMIT, check_robots, has_captcha, public_get
from .tables import PublicTable
from .types import FetchError, FetchedPage, PageSpec

HOST = "https://www.lifecarehll.com"
LISTING = HOST + "/tender"
ARCHIVE = LISTING + "/archive/p/1"
DEEP_PAGE_COUNT = 9
PAGES = (PageSpec("tenders-1", 1, LISTING),) + tuple(
    PageSpec(f"tenders-{n}", n, f"{LISTING}/index/p/{n}") for n in range(2, DEEP_PAGE_COUNT + 1)
)
HEADERS = ("Sl. No", "Title", "Ref. No.", "Department/ Category")
REFERENCE = re.compile(r"\bGEM[ /]+(20\d\d)\s*/\s*([BR])\s*/[ /]*(\d{4,18})\b", re.I)
REGION = re.compile(
    r"\b(?:himachal(?:l)? pradesh|uttarakhand|punjab|chandigarh|haryana|jammu|kashmir|"
    r"shimla|bilaspur|dehradun|haldwani|srinagar|rohtak|patiala|amritsar|faridkot|jhajjar|sangrur|"
    r"bathinda|mohali|s\.?\s*a\.?\s*s\.?\s+nagar|mullanpur|ludhiana|nangal|rishikesh|"
    r"bhaderwah|doda|gandoh|thathri|nerchowk|kullu|karnal|faridabad|panchkula|sonipat)\b", re.I,
)
PACKAGE = re.compile(
    r"\b(?:critical care blocks?|life[- ]?support equipment|(?:ot|operat(?:ion|ing) theatre) equipment|"
    r"machinery\s*&\s*equipment.{0,90}(?:cancer institute|hospital|medical college))\b", re.I,
)
AMENDMENT = re.compile(r"\b(?:am+endments?|clarifications?)\b", re.I)
TOKEN = r"[0-9a-f]{32}[A-Za-z0-9_-]{1,32}"
ARCHIVE_DETAIL = re.compile(re.escape(LISTING + "/view/p/1/reference/") + f"({TOKEN})")
ARCHIVE_FOLLOWUP_BATCH = 29  # Leave one worker followup slot to continue the same index.
ARCHIVE_FIRST_PAGE = PageSpec("archive", 100, ARCHIVE)


def first_party_url(url, path):
    return bool(re.fullmatch(re.escape(HOST + path) + TOKEN, url))


def gem_reference(value):
    found = {(year, letter.upper(), number) for year, letter, number in REFERENCE.findall(value)}
    if len(found) == 1:
        return "GEM/{}/{}/{}".format(*found.pop())
    return None


class HLLTables(PublicTable):
    def __init__(self, html):
        super().__init__("hll-table")
        self.tables = []
        self.feed(html)
        self.close()
        if self.depth:
            raise ValueError("HLL returned a truncated table.")

    def handle_starttag(self, tag, attrs):
        if tag == "table" and not self.depth and "table_general" in (dict(attrs).get("class") or "").split():
            attrs = [*attrs, ("id", self.table_id)]
        super().handle_starttag(tag, attrs)

    def handle_endtag(self, tag):
        was_table = tag == "table" and self.depth == 1
        super().handle_endtag(tag)
        if was_table:
            self.tables.append(self.rows)
            self.rows = []
            self.closed = False


def parse_listing(html, page):
    tables = HLLTables(html).tables
    if (len(tables) != 1 or not 2 <= len(tables[0]) <= 16
            or tuple(cell.text for cell in tables[0][0]) != HEADERS):
        raise ValueError("The HLL public tender listing changed.")
    notices = []
    used = set()
    for number, row in enumerate(tables[0][1:], start=(page.number - 1) * 15 + 1):
        if len(row) != 4 or row[0].text != str(number) or len(row[1].links) != 1:
            raise ValueError("HLL returned an unexpected tender row or a different page.")
        title, reference, category = (cell.text for cell in row[1:])
        url = row[1].links[0]
        if not title or not first_party_url(url, "/tender/view/reference/") or url in used:
            raise ValueError("HLL returned an unexpected or duplicate detail link.")
        used.add(url)
        if excluded_institution(title):
            continue
        supplemental, signals = notice_signals(title)
        notices.append({
            "key": stable_hash("hll", url), "kind": "supplemental" if supplemental else "tender",
            "reference": gem_reference(reference) or reference or None, "institution_reference": reference,
            "listing_category": category, "listing_title": title, "notice_url": url, "url": url,
            **signals,
        })
    return notices


def notice_signals(title):
    supplemental = bool(SUPPLEMENTAL.search(title) or AMENDMENT.search(title))
    candidate = bool(REGION.search(title) and not NON_ACQUISITION.search(title) and not supplemental)
    signals = equipment_signals(title, candidate)
    if candidate and PACKAGE.search(title) and re.search(r"\bequipment\b", title, re.I) and not signals["categories"]:
        signals["potential_medical"] = True
    return supplemental, signals


def enrich_notice(notice, html, *, archive=False):
    sections = {}
    for rows in HLLTables(html).tables:
        if not rows or len(rows[0]) != 1:
            raise ValueError("HLL changed its notice detail tables.")
        label = rows[0][0].text.rstrip(":")
        if label in sections:
            raise ValueError("HLL duplicated a detail section.")
        sections[label] = rows[1:]
    if not {"Basic Details", "Dates", "Documents"} <= sections.keys():
        raise ValueError("HLL omitted an expected detail section.")
    basic = {r[0].text.rstrip(":"): r[1].text for r in sections["Basic Details"] if len(r) == 2}
    title, reference = basic.get("Tender Title"), basic.get("Tender Reference Number")
    if (not title or not reference or (not archive and (title != notice["listing_title"]
            or reference != notice["institution_reference"]))
            or not re.fullmatch(r"[0-9]{1,12}", basic.get("Tender ID", ""))):
        raise ValueError("HLL's listing and detail identities disagree.")
    if archive:
        supplemental, signals = notice_signals(title)
        if excluded_institution(title) or not (supplemental or signals["categories"] or signals.get("potential_medical")):
            raise ValueError("HLL's archive detail no longer matches the reviewed acquisition scope.")
        notice.update(listing_title=title, institution_reference=reference, reference=gem_reference(reference) or reference,
                      listing_category=basic.get("Tender Category"), kind="supplemental" if supplemental else "tender",
                      **signals)
    dates = {r[0].text: r[1].text for r in sections["Dates"] if len(r) == 2}
    links = []
    unknown = 0
    for row in sections["Documents"]:
        if len(row) != 3 or not row[2].links:
            raise ValueError("An HLL document row changed.")
        for url in row[2].links:
            if archive:
                # The archive browser context supplies /p/1; HLL's canonical file endpoint uses the same token.
                url = url.replace(HOST + "/file/download/p/1/reference/", HOST + "/file/download/reference/", 1)
            if first_party_url(url, "/file/download/reference/"):
                links.append({"label": row[0].text, "url": url})
            else:
                unknown += 1
    primary = next((doc for doc in links if doc["label"].casefold() == "tender details"), None)
    if primary:
        notice["url"] = primary["url"]
    notice.update(listing_notice_id=basic["Tender ID"], listing_location=basic.get("Location"),
                  listed_publication_text=dates.get("ePublished Date"),
                  listed_end_date_text=dates.get("Bid Submission Closing Date"),
                  listed_opening_date_text=dates.get("Bid Opening Date"),
                  linked_notices=[doc for doc in links if doc != primary], unreviewed_related_count=unknown)


class HLLArchive(HTMLParser):
    def __init__(self, html):
        super().__init__()
        self.in_archive = False
        self.archive_seen = False
        self.anchor = None
        self.links = {}
        self.feed(html)
        self.close()
        if not self.archive_seen or self.in_archive or not self.links:
            raise ValueError("HLL did not return the complete public archive index.")

    def handle_starttag(self, tag, attrs):
        attrs = dict(attrs)
        if tag == "div" and "blog_archive" in (attrs.get("class") or "").split():
            if self.archive_seen:
                raise ValueError("HLL duplicated its archive index.")
            self.archive_seen = self.in_archive = True
        elif self.in_archive and tag == "a":
            url = attrs.get("href") or ""
            if ARCHIVE_DETAIL.fullmatch(url):
                self.anchor = (url, [])
            elif url != "#":
                raise ValueError("HLL changed an archive notice link.")

    def handle_data(self, data):
        if self.anchor:
            self.anchor[1].append(data)

    def handle_endtag(self, tag):
        if tag == "a" and self.anchor:
            url, parts = self.anchor
            title = " ".join("".join(parts).split())
            if not title or url in self.links:
                raise ValueError("HLL returned an unexpected or duplicate archive notice.")
            self.links[url] = title
            self.anchor = None
        elif tag == "div" and self.in_archive:
            self.in_archive = False


def archive_position(page):
    if page == ARCHIVE_FIRST_PAGE:
        return 0, None
    if page and page.url == ARCHIVE:
        match = re.fullmatch(r"archive:([1-9][0-9]{0,5}):([0-9a-f]{64})", page.key)
        if match:
            offset = int(match[1])
            if offset % ARCHIVE_FOLLOWUP_BATCH == 0 and page.number == 100 + offset // ARCHIVE_FOLLOWUP_BATCH:
                return offset, match[2]
    return None


def archive_detail_position(page):
    if page and 20_000 <= page.number <= 1_000_000 and (match := ARCHIVE_DETAIL.fullmatch(page.url)):
        identity = re.fullmatch(rf"archive-detail:{re.escape(match[1])}:([a-f0-9]{{64}})", page.key)
        if identity:
            return match[1], identity[1]
    return None


class HLLAdapter(InstitutionalListingAdapter):
    def __init__(self):
        super().__init__("hll", PAGES, parse_listing, "hll-tenders-v1",
                         f"HLL current register. Quick checks page one and Deep checks up to page {DEEP_PAGE_COUNT}. "
                         "Regional equipment titles receive a first-party detail check. "
                         "Archives, independent GeM amendments and unlabelled destinations need separate checks.")

    def plan(self):
        return [PAGES[0]]

    def plan_deep(self):
        return list(PAGES)

    def plan_comprehensive(self):
        return [*PAGES, ARCHIVE_FIRST_PAGE]

    def accepts_page(self, page):
        return super().accepts_page(page) or archive_position(page) is not None or archive_detail_position(page) is not None

    def fetch(self, page):
        archive = archive_position(page)
        if archive is not None:
            return self.fetch_archive(page, *archive)
        archive_detail = archive_detail_position(page)
        if archive_detail:
            return self.fetch_archive_detail(page, *archive_detail)
        result = super().fetch(page)
        fingerprints = [result.content_fingerprint]
        total = result.byte_length
        for notice in result.data:
            if not (notice["categories"] or notice.get("potential_medical")):
                continue
            url = notice["notice_url"]
            check_robots(url, HOST + "/robots.txt")
            body = public_get(url, content_type="text/html", limit=HTML_LIMIT)
            try:
                enrich_notice(notice, body.decode("utf-8-sig"))
            except ValueError:
                if has_captcha(body.decode("utf-8", errors="replace")):
                    raise FetchError("CAPTCHA_REQUIRED", "HLL requested a CAPTCHA for a tender detail.") from None
                raise FetchError("PARSE_ERROR", "An HLL tender detail no longer matches its listing.") from None
            fingerprints.append(sha256(body).hexdigest())
            total += len(body)
        return replace(result, byte_length=total, content_fingerprint=stable_hash(*fingerprints))

    def fetch_archive(self, page, offset, expected):
        check_robots(page.url, HOST + "/robots.txt")
        body = public_get(page.url, content_type="text/html", limit=HTML_LIMIT)
        try:
            links = HLLArchive(body.decode("utf-8-sig")).links
        except ValueError:
            if has_captcha(body.decode("utf-8", errors="replace")):
                raise FetchError("CAPTCHA_REQUIRED", "HLL requested a CAPTCHA for its archive.") from None
            raise FetchError("PARSE_ERROR", "HLL no longer matches the reviewed archive index.") from None
        scoped = []
        for url, title in links.items():
            supplemental, signals = notice_signals(title)
            if excluded_institution(title):
                continue
            if supplemental:
                _, signals = notice_signals(AMENDMENT.sub("", SUPPLEMENTAL.sub("", title)))
            if signals["categories"] or signals.get("potential_medical"):
                scoped.append((url, title))
        fingerprint = stable_hash(*(value for notice in scoped for value in notice))
        if expected is not None and (fingerprint != expected or offset >= len(scoped)):
            raise FetchError("RESULT_SET_CHANGED", "HLL changed the selected archive records before continuation.")
        end = offset + ARCHIVE_FOLLOWUP_BATCH
        followups = [PageSpec(f"archive-detail:{url.rsplit('/', 1)[1]}:{stable_hash(title)}", 20_000 + index, url)
                     for index, (url, title) in enumerate(scoped[offset:end], offset)]
        if end < len(scoped):
            followups.append(PageSpec(f"archive:{end}:{fingerprint}", 100 + end // ARCHIVE_FOLLOWUP_BATCH, ARCHIVE))
        notices = [{"key": stable_hash("hll-archive-index", url), "kind": "archive_index",
                    "listing_title": title, "notice_url": url, "url": url, "reference": None, "categories": []}
                   for url, title in scoped[offset:end]]
        return FetchedPage(notices, len(body), sha256(body).hexdigest(), page, tuple(followups), len(links),
                           "Public HLL archive index with detail checkpoints for regional equipment and amendment titles.")

    def fetch_archive_detail(self, page, identifier, title_hash):
        check_robots(page.url, HOST + "/robots.txt")
        body = public_get(page.url, content_type="text/html", limit=HTML_LIMIT)
        canonical_detail = LISTING + "/view/reference/" + identifier
        notice = {"key": stable_hash("hll", canonical_detail), "url": page.url, "notice_url": page.url,
                  "listing_section": "archive"}
        try:
            enrich_notice(notice, body.decode("utf-8-sig"), archive=True)
            if stable_hash(notice["listing_title"]) != title_hash:
                raise ValueError("HLL's archive index and detail titles disagree.")
        except ValueError:
            if has_captcha(body.decode("utf-8", errors="replace")):
                raise FetchError("CAPTCHA_REQUIRED", "HLL requested a CAPTCHA for an archive detail.") from None
            raise FetchError("PARSE_ERROR", "HLL no longer matches the reviewed archive detail.") from None
        if not first_party_url(notice["url"], "/file/download/reference/"):
            notice.update(key=stable_hash("hll-archive-no-primary", canonical_detail), categories=[], potential_medical=False)
        return FetchedPage([notice], len(body), sha256(body).hexdigest(), page)


ADAPTER = HLLAdapter()
