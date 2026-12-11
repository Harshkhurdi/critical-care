"""Read GeM auction covers and the separate public evaluation evidence."""

from datetime import datetime
from hashlib import sha256
from html.parser import HTMLParser
import re
import unicodedata

from .adapters import gem, gem_public_status as public_status
from .adapters.public_http import HTML_LIMIT, public_get
from .adapters.types import FetchError


RA_NUMBER = re.compile(r"RA Number:\s*(GEM/[0-9]{4}/R/[1-9][0-9]{0,17})")
RA_STAMP = re.compile(r"[0-9]{2}-[0-9]{2}-[0-9]{4} [0-9]{2}:[0-9]{2}:[0-9]{2}")
PARENT_CLAUSE = "Please refer to Bid document of "
PARENT_BID = re.compile(
    re.escape(PARENT_CLAUSE)
    + r"(GEM/[0-9]{4}/B/[1-9][0-9]{0,17}) for technical specification, terms & conditions and other details\."
)
AUTO_EXTENSION = re.compile(
    r"If any seller submits the offer price during last 15 minutes of RA end time, then RA will be "
    r"automatically extended for next 15 minutes from the last participation time\. "
    r"There is no limit on such RA extension cycle\."
)


def scheduled_time(lines, label):
    values = [value for field, value in zip(lines, lines[1:]) if field == label]
    if len(values) != 1 or lines[-1] == label or not RA_STAMP.fullmatch(values[0]):
        return None
    try:
        return datetime.strptime(values[0], "%d-%m-%Y %H:%M:%S"), values[0]
    except ValueError:
        return None


def extract_reverse_auction(sections):
    if not sections:
        return None
    location, text = sections[0]
    lines = [" ".join(line.split()) for line in text.splitlines() if line.strip()]
    heading = next((index for index, pair in enumerate(zip(lines, lines[1:]))
                    if pair == ("RA Document", "RA Details")), None)
    if heading is None:
        return None

    fields, excerpts, notes = {}, {}, []

    def record(key, value, excerpt):
        fields[key] = {"value": value, "location": location}
        excerpts[key] = excerpt

    numbers = [line for line in lines if line.startswith("RA Number:")]
    reference = RA_NUMBER.fullmatch(numbers[0]) if len(numbers) == 1 else None
    if not reference or numbers[0] not in lines[:heading]:
        notes.append("An exact, unique auction number was not established on the reverse-auction cover.")
        return fields, excerpts, notes
    record("bid_reference", reference[1], reference[0])

    details = lines[heading + 2:]
    parent_lines = [index for index, line in enumerate(details) if line.startswith(PARENT_CLAUSE)]
    parent = PARENT_BID.match(" ".join(details[parent_lines[0]:])) if len(parent_lines) == 1 else None
    if parent:
        record("ra_parent_bid_reference", parent[1], parent[0])
    else:
        notes.append("An exact, unique parent bid reference was not established on the reverse-auction cover.")

    start = scheduled_time(details, "RA Start Date/Time")
    end = scheduled_time(details, "RA End Date/Time")
    if start and end and start[0] < end[0]:
        record("ra_scheduled_start", start[1], f"RA Start Date/Time: {start[1]}")
        record("ra_scheduled_end", end[1], f"RA End Date/Time: {end[1]}")
    else:
        notes.append("The printed reverse-auction schedule was missing, ambiguous, or invalid.")

    if details.count("Auto Extension") == 1:
        policy = AUTO_EXTENSION.match(" ".join(details[details.index("Auto Extension") + 1:]))
        if policy:
            record("ra_auto_extension", "Automatic extension stated in the auction document", policy[0])
    return fields, excerpts, notes


class ResultDetails(HTMLParser):
    """Read the labelled paragraphs in the auction details panel only."""

    def __init__(self):
        super().__init__()
        self.depth = 0
        self.panels = 0
        self.paragraph = None
        self.hrefs = []
        self.rows = []

    def handle_starttag(self, tag, attrs):
        attributes = dict(attrs)
        if tag == "div" and attributes.get("id") == "collapseOne":
            self.panels += 1
            self.depth = 1
        elif tag == "div" and self.depth:
            self.depth += 1
        if self.depth and tag == "p":
            self.paragraph = []
            self.hrefs = []
        elif self.paragraph is not None and tag == "a":
            self.hrefs.append(attributes.get("href"))

    def handle_endtag(self, tag):
        if self.depth and tag == "p" and self.paragraph is not None:
            self.rows.append((" ".join("".join(self.paragraph).split()), self.hrefs))
            self.paragraph = None
        if tag == "div" and self.depth:
            self.depth -= 1

    def handle_data(self, data):
        if self.paragraph is not None:
            self.paragraph.append(data)

    def labelled(self, label):
        prefix = label + ":"
        values = [txt[len(prefix):].strip() for txt, _ in self.rows if txt.startswith(prefix)]
        return values[0] if len(values) == 1 else None


def result_fields(body, reference, identifier, row, url):
    try:
        html = body.decode("utf-8-sig")
        if gem.has_captcha(html):
            raise FetchError("CAPTCHA_REQUIRED", "GeM requested human verification for the auction result.")
        parser = ResultDetails()
        parser.feed(html)
        parser.close()
        number_paragraphs = [(txt, links) for txt, links in parser.rows if txt.startswith("RA Number:")]
        if (parser.panels != 1 or parser.depth or number_paragraphs != [
                (f"RA Number: {reference}", [f"/showradocumentPdf/{identifier}"])]):
            raise ValueError
        label = parser.labelled("RA Status")
        if label != "Active":
            # More portal labels can be added when their result pages are reviewed.
            raise ValueError
        result = [("ra_portal_status", "RA Status", label)]
        for key, name, field in (("ra_result_start", "Start", "final_start_date_sort"),
                                 ("ra_result_end", "End", "final_end_date_sort")):
            clock = public_status.source_clock(row, field)
            printed = parser.labelled(f"RA {name} Date / Time")
            if not clock or clock.strftime("%d-%m-%Y %H:%M:%S") != printed:
                raise ValueError
            result.append((key, f"RA {name} Date / Time", printed))
    except (UnicodeError, ValueError):
        raise FetchError("PARSE_ERROR", "The auction details, original link, or result clocks could not be matched.") from None
    digest = sha256(body).hexdigest()
    return [public_status.observation(field, value, "GeM auction result, RA Details",
                                      f"{label}: {value}", url, digest) for field, label, value in result]


PARENT_CONDITION = (
    "Reverse Auction would be conducted amongst all the technically qualified bidders except the Highest quoting "
    "bidder. The technically qualified Highest Quoting bidder will not be allowed to participate in RA. However, H-1 "
    "will also be allowed to participate in RA in following cases:"
)
H1_EXCEPTIONS = (
    "i. If number of technically qualified bidders are only 2 or 3.",
    "ii. If Buyer has chosen to split the bid amongst N sellers, and H1 bid is coming within N.",
    "iii. In case Primary product of only one OEM is left in contention for participation in RA on elimination of H-1.",
    "iv. If L-1 is non-MSE and H-1 is eligible MSE and H-1 price is coming within price band of 15% of Non-MSE L-1",
    "v. If L-1 is non-MII and H-1 is eligible MII and H-1 price is coming within price band of 20% of Non-MII L-1",
)


def parent_rule(sections, reference, url, digest):
    normalized = [(page, unicodedata.normalize("NFKC", text)) for page, text in sections]
    if not normalized:
        return None
    cover_references = re.findall(r"\bBid Number:\s*(GEM/[0-9]{4}/B/[1-9][0-9]{0,17})\s*$",
                                  normalized[0][1], re.M)
    rule = "RA Qualification Rule H1-Highest Priced Bid Elimination"
    if cover_references != [reference] or sum(" ".join(text.split()).count(rule) for _, text in normalized) != 1:
        return None
    clause = " ".join((PARENT_CONDITION, *H1_EXCEPTIONS))
    matches = [page for page, text in normalized if clause in " ".join(text.split())]
    if len(matches) != 1:
        return None
    return public_status.observation(
        "ra_participation_rule",
        "Original bid’s technically qualified bidders only. The highest-priced bidder is excluded unless a stated exception applies.",
        matches[0], clause, url, digest,
    )


RESULT_CONTROLS = (
    "if(type == 'bidrastatus')", "Bid-End-Date-Latest",
    """'["Not Evaluated","Technical Evaluation","Financial Evaluation","Bid Award"]'""",
    "awardStatus =bidStatusJson[bidData.b_buyer_status]", "var page_link= 'getBidResultView'",
    "if(bidData.ba_is_single_packet == 1)", "if(bidData.b_eval_type == 0)", 'value="View RA Results"',
    """href="/bidding/bid/'+page_link+'/'+ b_id +'""",
    """href="showbidDocument/' + bidData.b_id_parent""", "var doc_lbl = 'showradocumentPdf'",
)


def check_result(reference, *, include_parent=True):
    """Read an exact standard RA card and its same-ID result; never declare bidder eligibility."""
    if not re.fullmatch(r"GEM/[0-9]{4}/R/[1-9][0-9]{0,17}", reference or ""):
        raise FetchError("UNSUPPORTED_ROUTE", "The auction status lookup requires an exact auction number.")
    row, digest = public_status.standard_row(reference, "bidrastatus", RESULT_CONTROLS)
    if not row or any(public_status.scalar(row, key) != value for key, value in (
            ("b_bid_type", "2"), ("b_eval_type", "0"), ("ba_is_single_packet", "0"),
            ("b_status", "1"), ("b_is_inactive", "0"), ("b_buyer_status", "2"))):
        return [], digest
    identifier, parent_id, parent = (public_status.scalar(row, key) for key in
                                     ("b_id", "b_id_parent", "b_bid_number_parent"))
    if (not re.fullmatch(r"GEM/[0-9]{4}/B/[1-9][0-9]{0,17}", parent or "")
            or not all(re.fullmatch(r"[1-9][0-9]{0,17}", key or "") for key in (identifier, parent_id))
            or identifier == parent_id):
        return [], digest
    url = f"{gem.ORIGIN}/bidding/bid/getBidResultView/{identifier}"
    gem.check_robots(url, gem.ROBOTS)
    body = public_get(url, content_type="text/html", limit=HTML_LIMIT, referer=gem.LISTING)
    evidence = result_fields(body, reference, identifier, row, url)
    for field, label, value in (("ra_parent_bid_reference", "Bid No.", parent),
                                ("ra_evaluation_stage", "Status", "Financial Evaluation")):
        evidence.append(public_status.observation(field, value, "GeM exact Bid/RA Status card",
                                                   f"{reference} — {label}: {value}", gem.LISTING, digest))
    parent_url = f"{gem.ORIGIN}/showbidDocument/{parent_id}"
    if include_parent:
        # Import at use time: the document extractor also reads RA covers.
        from .auto_verify_sources import retrieve_document
        from .document_extract import pdf_sections

        blob, _ = retrieve_document(parent_url)
        try:
            sections, _, _, _ = pdf_sections(blob, allow_ocr=False)
        except (RuntimeError, ValueError):
            sections = []
        condition = parent_rule(sections, parent, parent_url, sha256(blob).hexdigest())
        if condition:
            evidence.append(condition)
    return [{"reference": reference, "url": f"{gem.ORIGIN}/showradocumentPdf/{identifier}",
             "parent_reference": parent, "parent_url": parent_url, "legal_evidence": evidence}], digest
