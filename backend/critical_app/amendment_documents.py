"""Evidence from GeM corrigenda and official buyer publications."""

from datetime import datetime
import re
from urllib.parse import urlsplit

import pymupdf


BID = r"GEM/[0-9]{4}/B/[1-9][0-9]{0,17}"
COVER = re.compile(rf"(?m)^Bid Corrigendum\s*\n({BID}-C[1-9][0-9]{{0,5}})\s*$")
REFERENCE = re.compile(rf"(?im)^Ref No of GeM Bid No\.:\s*({BID})\s*$")
ISSUE_DATE = re.compile(r"(?im)^Issue Date:\s*(\d{2}-\d{2}-\d{4})\s*$")
UPLOAD_HOST = "fulfilment.gem.gov.in"
UPLOAD = re.compile(
    r"fileDownloadPath=SLA_UPLOAD_PATH/[0-9]{4}/(?:Jan|Feb|Mar|Apr|May|Jun|Jul|Aug|Sep|Oct|Nov|Dec)/"
    r"(GEM_[0-9]{4}_B_[1-9][0-9]{0,17})/CLM[0-9]{4}/[A-Za-z0-9_-][A-Za-z0-9._-]{0,230}\.pdf"
)
BUYER_LABEL = "Buyer uploaded ATC document"
SUPERSEDES = re.compile(r"Following terms and conditions supersede all existing.{1,120}?"
                        r"given in the bid document or any previous corrigendum\.", re.I)
GEM_BID_ORIGIN = "https://bidplus.gem.gov.in"
GEM_DOCUMENT_ID = r"[1-9][0-9]{0,17}"
PRINT_ORIGINAL = re.compile(rf"Bid Number: ({BID}) \(/showbidDocument/({GEM_DOCUMENT_ID})\)")
PRINT_CLOCK = r"[0-9]{2}:[0-9]{2}:[0-9]{2}"
PRINT_DAY_FIRST = rf"[0-9]{{2}}-[0-9]{{2}}-[0-9]{{4}} {PRINT_CLOCK}"
PRINT_YEAR_FIRST = rf"[0-9]{{4}}-[0-9]{{2}}-[0-9]{{2}} {PRINT_CLOCK}"
PRINT_EXTENSION = re.compile(
    rf"({PRINT_YEAR_FIRST})\nBid extended to ({PRINT_YEAR_FIRST})\nBid Opening Date\s*:\s*({PRINT_YEAR_FIRST})"
)
PRINT_MATERIAL = re.compile(
    rf"({PRINT_YEAR_FIRST})\nHash Value \(Algorithm - SHA256\):\n([a-fA-F0-9]{{64}})"
    rf"\nDownload\n\((/bidding/buyer/showcorrigendumpdf/{GEM_DOCUMENT_ID}/({GEM_DOCUMENT_ID}))\)"
)


def printed_value(lines, pattern):
    values = [matching.groups() for line in lines if (matching := re.fullmatch(pattern, line))]
    return values[0] if len(values) == 1 else ()


def linked_anchor(page, label, url):
    anchors = page.search_for(label)
    links = {link.get("uri") for link in page.get_links() if link.get("uri") and
             any(link["from"].intersects(anchor) for anchor in anchors)}
    return links == {url}


def buyer_finalization_history(content, page, bid_id, location):
    # The print renders each action and the SHA before the page footer.
    timeline = content.partition("\nWEB INFO\n")
    if not timeline[1]:
        return []
    entries = re.split(r"(?m)^Modified On: ", timeline[0])[1:]
    if not 1 <= len(entries) <= 12:
        return []
    history = []
    for entry in entries:
        value = entry.strip()
        if extension := PRINT_EXTENSION.fullmatch(value):
            issued, closing, opening = extension.groups()
            if not issued <= closing < opening:
                return []
            history.append(dict(kind="extension", issued=issued, closing=closing, opening=opening, location=location))
        elif material := PRINT_MATERIAL.fullmatch(value):
            issued, digest, path, linked_bid_id = material.groups()
            url = GEM_BID_ORIGIN + path
            if linked_bid_id != bid_id or not linked_anchor(page, path, url):
                return []
            history.append(dict(kind="material", issued=issued, digest=digest.lower(), url=url, location=location))
        else:
            return []
    return history


def pdf_buyer_finalization(blob, sections):
    """Read a corroborating GeM print without treating the print as live procurement status."""
    if len(sections) < 2:
        return None
    location, first_page = sections[0]
    history_location, second_page = sections[1]
    lines = [" ".join(line.split()) for line in first_page.splitlines() if line.strip()]
    if not {"HOME (HTTPS://MKP.GEM.GOV.IN/DASHBOARD) / BID FINALIZATION", "Corrigendum Details", "Buyer Details"} <= set(lines):
        return None
    identity = printed_value(lines, PRINT_ORIGINAL)
    status = printed_value(lines, r"Bid Status: ([A-Za-z][A-Za-z ]{0,40})")
    quantity = printed_value(lines, r"Quantity: ([1-9][0-9]{0,8})")
    start = printed_value(lines, rf"Bid Start Date / Time: ({PRINT_DAY_FIRST})")
    closing = printed_value(lines, rf"Bid End Date / Time: ({PRINT_DAY_FIRST})")
    opening = printed_value(lines, rf"Bid Opening Date / Time: ({PRINT_DAY_FIRST})")
    if not all((identity, status, quantity, start, closing, opening)):
        return None
    reference, bid_id = identity
    original_url = f"{GEM_BID_ORIGIN}/showbidDocument/{bid_id}"
    second_lines = [" ".join(line.split()) for line in second_page.splitlines() if re.search(r"[A-Za-z0-9]", line)]
    with pymupdf.open(stream=blob, filetype="pdf") as pdf:
        if not linked_anchor(pdf[0], reference, original_url):
            return None
        history = buyer_finalization_history("\n".join(second_lines), pdf[1], bid_id, history_location)
    extensions = [entry for entry in history if entry["kind"] == "extension"]
    if not extensions or any(a["issued"] <= b["issued"] for a, b in zip(history, history[1:])):
        return None
    try:
        start, closing, opening = [datetime.strptime(value[0], "%d-%m-%Y %H:%M:%S").isoformat(" ")
                                   for value in (start, closing, opening)]
        for entry in history:
            for key in ("issued", "closing", "opening"):
                if key in entry:
                    datetime.strptime(entry[key], "%Y-%m-%d %H:%M:%S")
    except ValueError:
        return None
    if (not start < history[-1]["issued"] or (closing, opening) != (extensions[0]["closing"], extensions[0]["opening"])
            or any(a["closing"] <= b["closing"] for a, b in zip(extensions, extensions[1:]))):
        return None
    return dict(reference=reference, original_url=original_url, location=location, displayed_status=status[0],
                quantity=int(quantity[0]), submission_start=start, closing=closing, opening=opening, history=history)


def upload_reference(url):
    """The actual download query names its owning bid. Do not expand arbitrary paths."""
    parsed = urlsplit(url)
    if (parsed.scheme, parsed.netloc, parsed.path) != ("https", UPLOAD_HOST, "/contract/slafds") or parsed.fragment:
        return None
    match = UPLOAD.fullmatch(parsed.query)
    return match[1].replace("_", "/") if match else None


def upload_links(page, reference):
    anchors = page.search_for("Click here to view the file")
    labels = page.search_for(BUYER_LABEL)
    links = []
    for link in page.get_links():
        uri = link.get("uri", "")
        box = link["from"]
        if (not any(box.intersects(anchor) for anchor in anchors) or
                not any(abs(label.y0 - box.y0) < 5 and 0 <= box.x0 - label.x1 <= 15 for label in labels)):
            continue
        try:
            if upload_reference(uri) == reference and uri not in links:
                links.append(uri)
        except ValueError:
            continue
    return links


def technical_rows(page):
    """Read printed old/new cells only when aligned under the reviewed reply-sheet headers."""
    blocks = [(pymupdf.Rect(*block[:4]), " ".join(block[4].split())) for block in page.get_text("blocks")]
    headers = ("Tender Technical Specification", "Requested modifications (Representations)",
               "Reply to representations", "Amendments")
    columns = []
    for heading in headers:
        matches = [rect for rect, value in blocks if value.replace(" ", "").casefold() == heading.replace(" ", "").casefold()]
        if len(matches) != 1:
            return []
        columns.append(matches[0])
    if any(left.x1 >= right.x0 or abs(left.y0 - right.y0) > 6 for left, right in zip(columns, columns[1:])):
        return []
    serials = sorted((rect.y0, rect.x0, value) for rect, value in blocks
                     if rect.x1 < columns[0].x0 and rect.y0 > max(col.y1 for col in columns)
                     and re.fullmatch(r"[1-9][0-9]?", value))
    if not serials or [int(row) for _, _, row in serials] != list(range(1, len(serials) + 1)):
        return []
    revisions = []
    for (top, _, number), (bottom, _, _) in zip(serials, serials[1:]):
        # The next numbered row bounds the cells. An unbounded last row requires review.
        cells = []
        for index in (0, 2, 3):
            start = columns[index].x0 - 8
            end = columns[index + 1].x0 - 4 if index + 1 < len(columns) else page.rect.x1
            cell = [(r, v) for r, v in blocks if top - 4 <= r.y0 < bottom - 4 and
                    start <= r.x0 and r.x1 <= end and v.strip(" -–—")]
            if len(cell) != 1 or abs(cell[0][0].y0 - top) > 5 or cell[0][0].y1 >= bottom:
                break
            cells.append(cell[0][1])
        if len(cells) == 3 and cells[1] == "Accepted" and cells[0] != cells[2]:
            revisions.append({"row": number, "previous": cells[0], "revised": cells[2]})
    return revisions


def pdf_amendment(blob, sections):
    if not sections:
        return None
    first = sections[0][1]
    cover = COVER.search(first)
    if not cover and not any(REFERENCE.search(content) for _, content in sections):
        return None
    result = {"attachments": [], "technical_revisions": []}
    if cover:
        identifier = cover[1]
        result.update(identifier=identifier, reference=identifier.split("-C")[0], location=sections[0][0])
        terms = SUPERSEDES.search(" ".join(first.split()))
        if terms:
            result["superseding_terms"] = terms[0]
    with pymupdf.open(stream=blob, filetype="pdf") as pdf:
        for i, (location, content) in enumerate(sections):
            if cover and BUYER_LABEL in content:
                links = upload_links(pdf[i], result["reference"])
                if not links or content.count(BUYER_LABEL) != len(links):
                    result["unread_attachment"] = True
                for url in links:
                    result["attachments"].append({"location": location, "url": url})
            refs = REFERENCE.findall(content)
            dates = ISSUE_DATE.findall(content)
            if len(refs) != 1 or len(dates) != 1:
                continue
            if result.get("reference") and result["reference"] != refs[0]:
                result["conflicting_reference"] = True
                continue
            result["reference"] = refs[0]
            if not cover:
                result.update(appendix_date=dates[0], location=location)
            for change in technical_rows(pdf[i]):
                result["technical_revisions"].append({**change, "issue_date": dates[0], "location": location})
    return result
