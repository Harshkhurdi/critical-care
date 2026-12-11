"""Observe HMSCL's approved equipment rate contracts through its public catalogue."""

from hashlib import sha256
import re
from urllib.parse import parse_qsl, urljoin, urlsplit

from .institutional import listed_date
from .listings import ListingAdapter, matches_for, stable_hash
from .public_http import HTML_LIMIT, check_robots, has_captcha, public_get
from .tables import PublicTable
from .types import FetchedPage, FetchError, PageSpec


SOURCE = "hmscl"
ORIGIN = "https://hmscl.org.in"
URL = f"{ORIGIN}/Page.aspx?slug=equipment-instruments"
PAGE_SIZE = 25
HEADERS = (
    "Sr No", "Equipment / Instrument", "RC Number", "RC Rate in INR (excl. GST)",
    "Vendor", "Valid From", "Valid Till",
)
SCOPE = (
    "Official HMSCL approved equipment rate contracts. The listed dates describe contract validity. "
    "Tender submissions, original documents, quantities and contractual consignees require separate evidence."
)


def contract_page(number: int) -> PageSpec:
    url = URL if number == 1 else f"{URL}&q=&group=&level=&pageSize={PAGE_SIZE}&page={number}"
    return PageSpec(f"equipment-rate-contracts:{number}", number, url)


class RateContractTable(PublicTable):
    def __init__(self):
        super().__init__("hmscl-rate-contracts")
        self.counts: list[list[str]] = []
        self.inside_count = False
        self.inside_pager = False
        self.pager_text: list[str] = []
        self.pager_links: list[str] = []

    def handle_starttag(self, tag, attrs):
        attributes = dict(attrs)
        classes = attributes.get("class", "").split()
        if tag == "table" and "catalogue-table" in classes:
            attrs = [*attrs, ("id", self.table_id)]
        if tag == "p" and "catalogue-count" in classes:
            self.counts.append([])
            self.inside_count = True
        if tag == "nav" and "catalogue-pager" in classes:
            self.inside_pager = True
        if tag == "a" and self.inside_pager and attributes.get("href"):
            self.pager_links.append(attributes["href"])
        super().handle_starttag(tag, attrs)

    def handle_data(self, data):
        super().handle_data(data)
        if self.inside_count:
            self.counts[-1].append(data)
        if self.inside_pager:
            self.pager_text.append(data)

    def handle_endtag(self, tag):
        if tag == "p":
            self.inside_count = False
        if tag == "nav":
            self.inside_pager = False
        super().handle_endtag(tag)


def comparable_url(url: str) -> tuple:
    endpoint = urlsplit(url)
    return (
        endpoint.scheme, endpoint.netloc, endpoint.path, endpoint.fragment,
        sorted(parse_qsl(endpoint.query, keep_blank_values=True, max_num_fields=6)),
    )


def parse_rate_contracts(html: str, page: PageSpec) -> tuple[list[dict], int, tuple[PageSpec, ...]]:
    table = RateContractTable()
    table.feed(html)
    table.close()
    if not table.closed or not table.rows or tuple(cell.text for cell in table.rows[0]) != HEADERS:
        raise ValueError("The approved equipment rate contract table is missing or has changed.")
    count_label = " ".join("".join(table.counts[0]).split()) if len(table.counts) == 1 else ""
    count = re.fullmatch(r"([0-9]{1,9}) active contract\(s\) found\.", count_label)
    if count is None:
        raise ValueError("The equipment rate contract count is missing or has changed.")
    total = int(count[1])
    number = page.number
    first = (number - 1) * PAGE_SIZE + 1
    last = min(number * PAGE_SIZE, total)
    last_page = max(1, (total + PAGE_SIZE - 1) // PAGE_SIZE)
    page_text = " ".join(" ".join(table.pager_text).split())
    if number > last_page or re.findall(r"\bPage ([0-9]+) of ([0-9]+)\b", page_text) != [(str(number), str(last_page))]:
        raise ValueError("The catalogue returned a different rate contract page.")
    expected_range = f"Showing {first if total else 0}–{last} of {total}"
    if expected_range not in page_text or len(table.rows[1:]) != max(0, last - first + 1):
        raise ValueError("The rate contract table does not match its published range.")

    followups = ()
    if number < last_page:
        next_page = contract_page(number + 1)
        next_url = comparable_url(next_page.url)
        if not any(comparable_url(urljoin(page.url, link)) == next_url for link in table.pager_links):
            raise ValueError("The catalogue does not expose its next public result page.")
        followups = (next_page,)

    observations = []
    for ordinal, row in enumerate(table.rows[1:], first):
        if len(row) != len(HEADERS) or row[0].text != str(ordinal):
            raise ValueError("The rate contract table has an unexpected result row.")
        title, reference, _, _, start_text, end_text = (cell.text for cell in row[1:])
        start = listed_date(start_text, "%d %b %Y")
        end = listed_date(end_text, "%d %b %Y")
        if not title or not reference or not start or not end or end < start:
            raise ValueError("The rate contract is missing an identity or valid dates.")
        observations.append({
            "key": stable_hash(SOURCE, reference, title),
            "kind": "rate_contract",
            "reference": reference,
            "listing_title": title,
            "url": page.url,
            "categories": [],
            "equipment_categories": matches_for(title),
            "contract_valid_from": start,
            "contract_valid_till": end,
        })
    return observations, total, followups


class HMSCLRateContractsAdapter(ListingAdapter):
    def __init__(self):
        super().__init__(SOURCE, (contract_page(1),), self.parse_observations, "hmscl-rate-contracts-v1", SCOPE)

    @staticmethod
    def parse_observations(html: str, page: PageSpec) -> list[dict]:
        return parse_rate_contracts(html, page)[0]

    def accepts_page(self, page: PageSpec | None) -> bool:
        return page is not None and page.number > 0 and page == contract_page(page.number)

    def fetch(self, page: PageSpec) -> FetchedPage:
        if not self.accepts_page(page):
            raise FetchError("UNSUPPORTED_PAGE", "The page is outside the HMSCL approved equipment rate contracts.")
        check_robots(page.url, f"{ORIGIN}/robots.txt")
        body = public_get(page.url, content_type="text/html", limit=HTML_LIMIT)
        try:
            html = body.decode("utf-8-sig")
            if has_captcha(html):
                raise FetchError("CAPTCHA_REQUIRED", "HMSCL requested a CAPTCHA.")
            observations, total, followups = parse_rate_contracts(html, page)
        except ValueError as error:
            raise FetchError("PARSE_ERROR", str(error)) from None
        return FetchedPage(observations, len(body), sha256(body).hexdigest(), page, followups, total, SCOPE)


HMSCL_RATE_CONTRACTS_ADAPTER = HMSCLRateContractsAdapter()
