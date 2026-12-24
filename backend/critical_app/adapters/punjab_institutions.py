"""Read dated institutional tender registers from ICMR, GMC Patiala and NHM Punjab."""

from collections import Counter
from hashlib import sha256
from html.parser import HTMLParser
import re
from urllib.parse import quote, unquote, urlencode, urljoin, urlsplit, urlunsplit

from .hll import gem_reference
from .institutional import InstitutionalListingAdapter, listed_date
from .institutional_candidates import NON_ACQUISITION, SUPPLEMENTAL, equipment_signals
from .listings import excluded_institution, stable_hash
from .public_http import HTML_LIMIT, check_robots, has_captcha, public_get
from .tables import PublicTable, table_rows
from .types import FetchError, FetchedPage, PageSpec

ICMR = "icmr"
ICMR_URL = "https://www.icmr.gov.in/tenders"
ICMR_DEEP_PAGE_COUNT = 8
ICMR_SEARCHES = {
    "ventilator": "ventilator", "defibrillator": "defibrillator", "patient-monitor": "patient monitor",
    "infusion-pump": "infusion pump", "c-arm": "C-arm", "medical-equipment": "medical equipment",
}
PATIALA = "gmc-patiala"
PATIALA_URL = "https://tenders.gmcpatiala.edu.in/"
NHM = "nhm-punjab"
NHM_URL = "https://nhm.punjab.gov.in/nhmwebsite/tender.php"

ICMR_HEADERS = ("Serial Number", "Title", "Link", "Last Date")
PATIALA_HEADERS = ("Date of Submission", "Tender", "Last Date of Submission", "File", "Status")
SUPPLEMENT = re.compile(
    r"\b(?:amendment|amended tender|date extended|minutes|pre[ -]?bid|reply|objections? received)\b", re.I,
)
SERVICE_ONLY = re.compile(r"\b(?:amc|cmc|spare parts|annual maintenance)\b", re.I)
ACCESSORY_ONLY = re.compile(
    r"\b(?:c[ -]arm (?:compatibility|monitors?|covers?)|ventilator (?:circuits?|tubing|filters?)|"
    r"defibrillator (?:pads?|batteries)|(?:syringe|infusion) pump (?:sets?|tubing)|"
    r"pulse oximeter.{0,60}patient monitor)\b", re.I,
)

DOCUMENT_PATHS = {
    "www.icmr.gov.in": r"/icmrobject/(?:uploads/Tender|custom_data)/[0-9]{10}_[^/]{1,240}\.pdf",
    "tenders.gmcpatiala.edu.in": r"/uploads/[^/]{1,240}\.pdf",
    "nhm.punjab.gov.in": r"/advertisements/tenders/[^/]{1,240}\.(?:pdf|xlsx?)",
}


def document_route(value: str) -> tuple[str, str] | None:
    """Only document families reviewed in these three public registers."""
    try:
        url = urlsplit(value)
    except ValueError:
        return None
    path = unquote(url.path, errors="replace")
    pattern = DOCUMENT_PATHS.get(url.netloc)
    if (
        url.scheme != "https" or url.query or url.fragment or not pattern
        or not value.isprintable() or not path.isprintable()
        or any(character in path for character in ("\\", "%", "#", "?", "\ufffd"))
        or not re.fullmatch(pattern, path, re.I)
    ):
        return None
    return urlunsplit(("https", url.netloc, quote(path, safe="/"), "", "")), path.rsplit(".", 1)[1].lower()


def linked_documents(listing_url, links):
    documents = {}
    unknown = 0
    for label, href in dict.fromkeys(links):
        try:
            route = document_route(urljoin(listing_url, href))
        except ValueError:
            route = None
        if route and urlsplit(route[0]).netloc == urlsplit(listing_url).netloc:
            documents.setdefault(route[0], (label, route[1]))
        else:
            unknown += 1
    return documents, unknown


def build_notice(source, title, documents, unknown, page, **metadata):
    supplemental = bool(SUPPLEMENTAL.search(title) or SUPPLEMENT.search(title))
    usable = not supplemental and not (NON_ACQUISITION.search(title) or SERVICE_ONLY.search(title))
    primary = next((
        url for url, (label, kind) in documents.items()
        if kind == "pdf" and not (SUPPLEMENTAL.search(label) or SUPPLEMENT.search(label))
    ), None)
    # Retain an explicit compatibility qualifier: fluoroscopy is now a discovery
    # alias, so removing "C-Arm compatibility" would misread a compatible item
    # as a purchased C-arm. Other reviewed accessory-only phrases remain excluded.
    classification_title = title if re.search(r"\bcompatibility\b", title, re.I) else ACCESSORY_ONLY.sub("", title)
    identity = [source, primary or next(iter(documents), title)]
    if source == PATIALA:
        # The college reuses filenames across unrelated table entries.
        identity.extend((title, metadata.get("listed_first_date_text") or ""))
    return {
        "key": stable_hash(*identity),
        "kind": "supplemental" if supplemental else "tender",
        "reference": gem_reference(title) if source == ICMR and not supplemental else None,
        "listing_title": title,
        "url": primary or page.url,
        "linked_notices": [{"label": label, "url": url} for url, (label, _) in documents.items() if url != primary],
        "unreviewed_related_count": unknown,
        **metadata,
        **equipment_signals(classification_title, bool(usable and primary)),
    }


class ICMRTable(PublicTable):
    def __init__(self):
        super().__init__("icmr-tenders")
        self.link_text = None
        self.labels = {}
        self.search_values = []
        self.next_pages = []

    def handle_starttag(self, tag, attrs):
        attrs = dict(attrs)
        if tag == "input" and attrs.get("id") == attrs.get("name") == "search":
            self.search_values.append(attrs.get("value"))
        if tag == "a" and attrs.get("aria-label") == "Go to Next page":
            self.next_pages.append(attrs.get("href"))
        if tag == "table" and {"table", "table-bordered"} <= set(attrs.get("class", "").split()):
            attrs["id"] = self.table_id
        super().handle_starttag(tag, attrs.items())
        if tag == "a" and self.depth == 1 and self.cell is not None and attrs.get("href"):
            self.link_text = ((id(self.cell), attrs["href"]), [])

    def handle_data(self, data):
        super().handle_data(data)
        if self.link_text is not None:
            self.link_text[1].append(data)

    def handle_endtag(self, tag):
        if tag == "a" and self.link_text is not None:
            link, parts = self.link_text
            label = " ".join("".join(parts).split())
            label = re.split(r"\s*\(\s*[\d.]+\s*(?:KB|MB|GB)\s*\)", label, maxsplit=1, flags=re.I)[0]
            if label and label != "Download":
                self.labels[link] = label
            self.link_text = None
        super().handle_endtag(tag)


def read_icmr_table(html):
    table = ICMRTable()
    table.feed(html)
    table.close()
    if not table.closed or not table.rows or tuple(cell.text for cell in table.rows[0]) != ICMR_HEADERS:
        raise ValueError("The ICMR tender table is missing or its headings have changed.")
    return table


def parse_icmr(html, page):
    return parse_icmr_notices(read_icmr_table(html), page, page.number)


def parse_icmr_notices(table, page, ordinal):
    if not 2 <= len(table.rows) <= 51:
        raise ValueError("The ICMR tender table returned an unexpected row count.")

    notices = []
    for number, row in enumerate(table.rows[1:], start=(ordinal - 1) * 50 + 1):
        if len(row) != 4 or row[0].text != str(number) or not row[1].text:
            raise ValueError("The ICMR tender table returned an unexpected row or page.")
        title = row[1].text
        if excluded_institution(title):
            continue
        documents, unknown = linked_documents(page.url, [
            (table.labels.get((id(row[2]), href), "Listed document"), href) for href in row[2].links
        ])
        last_date = row[3].text
        notices.append(build_notice(
            ICMR, title, documents, unknown, page,
            listed_end_date=listed_date(last_date.replace(".", "").replace("Sept ", "Sep "), "%b %d, %Y"),
            listed_end_date_text=last_date or None,
        ))
    return notices


def parse_patiala(html, page):
    rows = table_rows(html, "example")
    if not rows or tuple(cell.text for cell in rows[0]) != PATIALA_HEADERS:
        raise ValueError("The GMC Patiala tender headings have changed.")
    notices = []
    for row in rows[1:]:
        if len(row) != 5 or not row[1].text:
            raise ValueError("The GMC Patiala tender register has an unexpected row.")
        title = row[1].text
        documents, unknown = linked_documents(page.url, [("Listed document", url) for url in row[3].links])
        notices.append(build_notice(
            PATIALA, title, documents, unknown, page,
            listed_first_date_text=row[0].text or None,
            listed_end_date=listed_date(row[2].text, "%Y-%m-%d"),
            listed_end_date_text=row[2].text or None,
            listed_status_text=row[4].text or None,
        ))
    unique = list({notice["key"]: notice for notice in notices}.values())
    url_counts = Counter(notice["url"] for notice in unique)
    for notice in unique:
        if notice["url"] != page.url and url_counts[notice["url"]] > 1:
            notice["unreviewed_related_count"] += 1
            notice["ambiguous_document_match"] = True
            notice["categories"] = []
            notice.pop("potential_medical", None)
    return unique


class NHMTenders(HTMLParser):
    def __init__(self):
        super().__init__()
        self.section = None
        self.sections = set()
        self.div_depth = 0
        self.current = None
        self.in_title = False
        self.link = None
        self.articles = []

    def handle_starttag(self, tag, attrs):
        attrs = dict(attrs)
        if tag == "div":
            if self.section is not None:
                self.div_depth += 1
            elif attrs.get("id") in {"active", "inactive"} and "tab-pane" in attrs.get("class", "").split():
                self.section = attrs["id"]
                if self.section in self.sections:
                    raise ValueError("NHM Punjab duplicated a tender section.")
                self.sections.add(self.section)
                self.div_depth = 1
        if self.section is None:
            return
        if tag == "article":
            if self.current is not None:
                raise ValueError("NHM Punjab returned a nested tender article.")
            self.current = ([], [])
        elif tag == "h4" and self.current is not None:
            self.in_title = True
        elif tag == "a" and self.current is not None and attrs.get("href"):
            self.link = (attrs["href"], [])

    def handle_data(self, data):
        if self.current is not None and self.in_title:
            self.current[0].append(data)
        if self.link is not None:
            self.link[1].append(data)

    def handle_endtag(self, tag):
        if tag == "div" and self.section is not None:
            self.div_depth -= 1
            if not self.div_depth:
                self.section = None
        if tag == "h4":
            self.in_title = False
        if tag == "a" and self.link is not None and self.current is not None:
            href, parts = self.link
            self.current[1].append((" ".join("".join(parts).split()), href))
            self.link = None
        if tag == "article" and self.current is not None:
            title, documents = self.current
            self.articles.append((self.section, " ".join("".join(title).split()), documents))
            self.current = None


def parse_nhm(html, page):
    panel = NHMTenders()
    panel.feed(html)
    panel.close()
    if panel.sections != {"active", "inactive"} or panel.section is not None or panel.current is not None:
        raise ValueError("NHM Punjab did not return both complete tender sections.")
    notices = []
    for section, title, links in panel.articles:
        if not title or section not in {"active", "inactive"}:
            raise ValueError("NHM Punjab returned an unexpected tender article.")
        documents, unknown = linked_documents(page.url, links)
        notices.append(build_notice(
            NHM, title, documents, unknown, page, listed_section="active" if section == "active" else "closed",
        ))
    return notices


class ICMRAdapter(InstitutionalListingAdapter):
    def plan(self):
        return [self.pages[0]]

    def plan_deep(self):
        return list(self.pages)

    def plan_comprehensive(self):
        return [*self.pages, *(icmr_search_page(key, 1) for key in ICMR_SEARCHES)]

    def accepts_page(self, page):
        return super().accepts_page(page) or icmr_search_position(page) is not None

    def fetch(self, page):
        position = icmr_search_position(page)
        if position is None:
            return super().fetch(page)
        key, ordinal = position
        check_robots(page.url, "https://www.icmr.gov.in/robots.txt")
        body = public_get(page.url, content_type="text/html", limit=HTML_LIMIT)
        try:
            table = read_icmr_table(body.decode("utf-8-sig"))
            if table.search_values != [ICMR_SEARCHES[key]] or len(table.next_pages) > 1:
                raise ValueError("ICMR returned a different title filter or pager.")
            empty = len(table.rows) == 2 and [cell.text for cell in table.rows[1]] == ["No data found."]
            if empty and (ordinal != 1 or table.next_pages):
                raise ValueError("ICMR returned an empty continuation page.")
            notices = [] if empty else parse_icmr_notices(table, page, ordinal)
            followups = ()
            if table.next_pages:
                next_page = icmr_search_page(key, ordinal + 1)
                if len(table.rows) != 51 or urljoin(page.url, table.next_pages[0] or "") != next_page.url:
                    raise ValueError("ICMR returned an unexpected next-page link.")
                followups = (next_page,)
        except ValueError:
            if has_captcha(body.decode("utf-8", errors="replace")):
                raise FetchError("CAPTCHA_REQUIRED", "ICMR requested a CAPTCHA for its title search.") from None
            raise FetchError("PARSE_ERROR", "ICMR no longer matches the expected title results.") from None
        return FetchedPage(notices, len(body), sha256(body).hexdigest(), page, followups,
                           scope_limit="ICMR results for a target equipment title search. Delivery and legal status require original evidence.")


def icmr_search_page(key, ordinal):
    fields = {"search": ICMR_SEARCHES[key], "date": ""}
    if ordinal > 1:
        fields["page"] = ordinal
    return PageSpec(f"title:{key}:{ordinal}", ordinal * 100 + list(ICMR_SEARCHES).index(key) + 1,
                    f"{ICMR_URL}?{urlencode(fields)}")


def icmr_search_position(page):
    if page and (match := re.fullmatch(r"title:([a-z-]+):([1-9][0-9]{0,4})", page.key)):
        key, ordinal = match[1], int(match[2])
        if key in ICMR_SEARCHES and page == icmr_search_page(key, ordinal):
            return key, ordinal
    return None


ICMR_ADAPTER = ICMRAdapter(
    ICMR, (PageSpec("tenders-1", 1, ICMR_URL),) + tuple(
        PageSpec(f"tenders-{number}", number, f"{ICMR_URL}?page={number}")
        for number in range(2, ICMR_DEEP_PAGE_COUNT + 1)
    ),
    parse_icmr, "icmr-tenders-v1",
    f"ICMR's public tender register and linked notices. Quick reads page one and Deep reads up to page {ICMR_DEEP_PAGE_COUNT}. "
    "Comprehensive also uses published equipment title searches. Separate CPPP and GeM notices, exact submission windows "
    "and delivery need additional checks.",
)
PATIALA_ADAPTER = InstitutionalListingAdapter(
    PATIALA, (PageSpec("tenders", 1, PATIALA_URL),), parse_patiala, "gmc-patiala-tenders-v1",
    "GMC Patiala's public institute tender table and listed PDFs. Many historical rows carry the same Active label. "
    "The label supplies no verified legal status. Punjab eProcurement separately publishes college bids.",
)
NHM_ADAPTER = InstitutionalListingAdapter(
    NHM, (PageSpec("tenders", 1, NHM_URL),), parse_nhm, "nhm-punjab-tenders-v1",
    "NHM Punjab's public Active and Closed tender sections with published documents. "
    "The section label supplies no verified legal status. Punjab eProcurement separately publishes some NHM bids.",
)
