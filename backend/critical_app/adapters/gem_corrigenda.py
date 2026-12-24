"""Check the amendment actions shown on an exact standard-bid result."""

from datetime import datetime
from hashlib import sha256
from html.parser import HTMLParser
import json
import re
from urllib.parse import urlencode
from urllib.request import Request

from critical_app.processing_metrics import measure

from . import gem
from .public_http import check_robots, has_captcha
from .types import FetchError

DETAILS = f"{gem.ORIGIN}/public-bid-other-details/"
CORRIGENDUM = f"{gem.ORIGIN}/bidding/bid/viewCorrigendum/"
STAMP = r"\d{4}-\d{2}-\d{2} \d{2}:\d{2}:\d{2}"


class AmendmentLookupError(FetchError):
    def __init__(self, failure, details_url, details_digest):
        super().__init__(failure.error_code, str(failure), retry_after_seconds=failure.retry_after_seconds,
                         http_status=failure.http_status)
        self.details_url = details_url
        self.details_digest = details_digest


class CorrigendumText(HTMLParser):
    def __init__(self):
        super().__init__()
        self.parts = []
        self.hidden = 0
        self.has_attachment = False
        self.download_links = 0
        self.embedded_attachment = False

    def handle_starttag(self, tag, attrs):
        if tag in {"script", "style", "template"}:
            self.hidden += 1
        if not self.hidden:
            if tag in {"a", "iframe", "object", "embed"}:
                self.has_attachment = True
                self.download_links += tag == "a"
                self.embedded_attachment |= tag != "a"
            if tag in {"tr", "div", "p", "br", "li", "h1", "h2", "h3", "h4"}:
                self.parts.append("\n")

    def handle_endtag(self, tag):
        if tag in {"script", "style", "template"} and self.hidden:
            self.hidden -= 1

    def handle_data(self, data):
        if not self.hidden:
            self.parts.append(data)


def parse_corrigendum(body: str):
    parser = CorrigendumText()
    parser.feed(body)
    parser.close()
    lines = [" ".join(line.split()) for line in "".join(parser.parts).splitlines() if line.strip()]
    # The public modal appends close and view controls after the dated notice.
    while lines[-2:] == ["×", "View(s)"]:
        del lines[-2:]
    if lines.count("Corrigendum Details") != 1 or not lines or lines[0] != "Corrigendum Details":
        raise FetchError("AMENDMENT_REVIEW", "GeM published a corrigendum with an unrecognized heading.")
    parts = re.split(r"(?=^Modified On:)", "\n".join(lines[1:]), flags=re.M)
    if not parts or parts[0] or not 2 <= len(parts) <= 13:
        raise FetchError("AMENDMENT_REVIEW", "GeM published a corrigendum with an unrecognized timeline.")
    history = []
    try:
        for part in parts[1:]:
            value = part.rstrip("\n")
            attachment = re.fullmatch(rf"Modified On:\s*({STAMP})\nDownload", value, re.I)
            if attachment:
                datetime.strptime(attachment[1], "%Y-%m-%d %H:%M:%S")
                history.append({"kind": "material", "issued": attachment[1]})
            else:
                history.append({"kind": "extension", **parse_extension(value)})
    except ValueError:
        raise FetchError("AMENDMENT_REVIEW", "GeM published a corrigendum with an invalid date.") from None
    extensions = [entry for entry in history if entry["kind"] == "extension"]
    material_count = len(history) - len(extensions)
    if (not extensions or parser.embedded_attachment or parser.download_links != material_count
            or any(left["issued"] <= right["issued"] for left, right in zip(history, history[1:]))
            or any(left["closing"] <= right["closing"] for left, right in zip(extensions, extensions[1:]))):
        raise FetchError("AMENDMENT_REVIEW", "GeM published a corrigendum whose chronology needs manual review.")
    latest = {key: value for key, value in extensions[0].items() if key != "kind"}
    if len(history) > 1:
        latest.update(history=history, material_review=bool(material_count))
    return latest


def parse_extension(value):
    match = re.fullmatch(
        rf"Modified On:\s*({STAMP})\nBid extended to\s+({STAMP})( \(Auto Extension\))?"
        rf"(?:\nBid Opening Date:\s*({STAMP})( \(Auto Extension\))?)?", value, re.I,
    )
    if not match:
        raise FetchError("AMENDMENT_REVIEW", "GeM published a corrigendum that needs manual review.")
    issued, closing, automatic, opening, opening_automatic = match.groups()
    if bool(automatic) != bool(opening_automatic):
        raise FetchError("AMENDMENT_REVIEW", "The published extension uses an unreviewed combination of date labels.")
    try:
        stamps = [datetime.strptime(stamp, "%Y-%m-%d %H:%M:%S") for stamp in (issued, closing, opening) if stamp]
        if stamps != sorted(stamps):
            raise ValueError
    except ValueError:
        raise FetchError("AMENDMENT_REVIEW", "The published corrigendum contains invalid or out-of-order dates.") from None
    return {"issued": issued, "closing": closing, "opening": opening}


def _validate_corrigendum_form(html):
    if not ("bidData.b_bid_type==1" in html.replace(" ", "") and "getOtherDetails" in html
            and "/public-bid-other-details/" in html and "/bidding/bid/viewCorrigendum/" in html
            and "view_corrigendum_modal" in html and "details.corrigendum" in html):
        raise FetchError("PARSE_ERROR", "GeM no longer exposes the reviewed public corrigendum actions.")


def _action_request(headers, token, url, content_type):
    return Request(url, data=urlencode({gem.CSRF_FIELD: token}).encode(), headers={
        **headers, "Accept": content_type, "Origin": gem.ORIGIN, "Referer": gem.LISTING,
        "Content-Type": "application/x-www-form-urlencoded; charset=UTF-8", "X-Requested-With": "XMLHttpRequest",
    })


def post_action(session, url, content_type):
    check_robots(url, gem.ROBOTS)
    opener, headers, _, token = session
    request = _action_request(headers, token, url, content_type)
    options = {}
    if isinstance(session, gem._PublicSearchSession):
        def refresh_search(deadline):
            fresh_session = gem.public_search_session(deadline=deadline)
            new_opener, new_headers, new_html, new_token = fresh_session
            _validate_corrigendum_form(new_html)
            session.form = fresh_session.form
            return new_opener, _action_request(new_headers, new_token, url, content_type)

        options["refresh_search"] = refresh_search
    content = gem.request_body(opener, request, {content_type, "text/html"}, **options)
    body = content.decode("utf-8-sig")
    if has_captcha(body):
        raise FetchError("CAPTCHA_REQUIRED", "The portal requested human verification.")
    return body, sha256(content).hexdigest()


@measure("corrigendum_verification")
def check_corrigendum(session, notice):
    if notice["gem_bid_type"] != "1":
        return None
    _validate_corrigendum_form(session[2])
    bid_id = gem.decimal(notice["gem_bid_id"])
    details_url = DETAILS + bid_id
    body, digest = post_action(session, details_url, "application/json")
    try:
        data = json.loads(body)
        flags = data["response"]
        if (type(data["status"]) is not int or data["status"] != 1 or type(data["code"]) is not int
                or data["code"] != 200 or type(flags["corrigendum"]) is not bool
                or type(flags["representation"]) is not bool):
            raise ValueError
    except (ValueError, KeyError, TypeError, RecursionError):
        raise FetchError("PARSE_ERROR", "GeM's public corrigendum flags could not be confirmed.") from None
    if not flags["corrigendum"]:
        return {"state": "none", "url": details_url, "digest": digest}
    url = CORRIGENDUM + bid_id
    try:
        body, amendment_digest = post_action(session, url, "text/html")
        if body.strip() == "0":
            raise FetchError("AMENDMENT_REVIEW", "GeM reports a corrigendum but did not return its contents.")
        chronology = parse_corrigendum(body)
        return {"state": "extension_with_material_review" if chronology.get("material_review") else "extension",
                "url": url, "digest": amendment_digest, "details_url": details_url, **chronology}
    except FetchError as error:
        raise AmendmentLookupError(error, details_url, digest) from None
    except (UnicodeError, ValueError, RecursionError):
        error = FetchError("AMENDMENT_REVIEW", "GeM published a corrigendum with unreadable contents.")
        raise AmendmentLookupError(error, details_url, digest) from None
