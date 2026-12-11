"""Bounded GETs for known public listing and robots.txt URLs."""

from datetime import datetime, timezone
from email.utils import parsedate_to_datetime
from html.parser import HTMLParser
from http.client import HTTPException, RemoteDisconnected
import logging
from math import ceil
import re
import ssl
from time import monotonic, sleep
from urllib.error import HTTPError, URLError
from urllib.parse import quote, unquote, urlencode, urlsplit
from urllib.request import HTTPRedirectHandler, HTTPSHandler, ProxyHandler, Request, build_opener

import truststore

from critical_app.processing_metrics import measure

from .nic_endpoints import is_nic_maintenance_redirect
from .types import FetchError

log = logging.getLogger(__name__)

USER_AGENT = "CriticalCareTenderIntelligence/0.1"
SOCKET_TIMEOUT = 8
RESPONSE_TIMEOUT = 15
ROBOTS_LIMIT = 512_000
HTML_LIMIT = 2_000_000
DISCONNECT_BACKOFF = (0.3, 0.6, 1.0, 1.5)
TLS_CONTEXT = truststore.SSLContext(ssl.PROTOCOL_TLS_CLIENT)


TRANSIENT_DISCONNECTS = (RemoteDisconnected, ConnectionResetError)


def is_remote_disconnect(error) -> bool:
    return isinstance(error, TRANSIENT_DISCONNECTS) or isinstance(getattr(error, "reason", None), TRANSIENT_DISCONNECTS)


def error_type_name(error) -> str:
    reason = getattr(error, "reason", None)
    return type(reason if isinstance(reason, BaseException) else error).__name__


def safe_target(url: str) -> str:
    parsed = urlsplit(url)
    return f"{parsed.netloc}{parsed.path or '/'}"


class NoRedirect(HTTPRedirectHandler):
    def http_error_302(self, req, fp, code, msg, headers):
        # Preserve the response for the default HTTP error handler without parsing Location.
        return None

    http_error_301 = http_error_303 = http_error_307 = http_error_308 = http_error_302


def retry_after(value):
    if value is None:
        return None
    value = value.strip()
    if re.fullmatch(r"[0-9]{1,10}", value):
        return int(value)
    try:
        retry_time = parsedate_to_datetime(value)
        if retry_time.tzinfo is None:
            retry_time = retry_time.replace(tzinfo=timezone.utc)
        return max(0, ceil((retry_time - datetime.now(timezone.utc)).total_seconds()))
    except (TypeError, ValueError, OverflowError):
        return None


class CaptchaControls(HTMLParser):
    def __init__(self):
        super().__init__()
        self.found = False

    def handle_starttag(self, tag, attrs):
        attrs = dict(attrs)
        if tag in {"input", "textarea"} and (attrs.get("type") or "").lower() != "hidden" and any(
            re.search(r"captcha", attrs.get(name) or "", re.IGNORECASE)
            for name in ("name", "id")
        ):
            self.found = True
        if tag in {"input", "textarea", "img"} and any(
            re.search(r"\bcaptcha\b", attrs.get(name) or "", re.IGNORECASE)
            for name in ("placeholder", "aria-label", "alt")
        ):
            self.found = True


def has_captcha(html):
    controls = CaptchaControls()
    controls.feed(html)
    return controls.found


def read_body(response, limit, deadline):
    length = response.headers.get("Content-Length")
    if length is not None:
        if not re.fullmatch(r"[0-9]{1,10}", length):
            raise FetchError("UNEXPECTED_RESPONSE", "The source sent an invalid content length.")
        length = int(length)
        if length > limit:
            raise FetchError("RESPONSE_TOO_LARGE", "The source response exceeded the byte limit.")
    if response.headers.get("Content-Encoding", "identity").lower() != "identity":
        raise FetchError("UNEXPECTED_RESPONSE", "The source returned an unsupported encoding.")

    body = bytearray()
    while monotonic() < deadline:
        chunk = response.read1(min(65_536, limit + 1 - len(body)))
        if monotonic() >= deadline:
            break
        if not chunk:
            if length is not None and len(body) != length:
                raise FetchError("NETWORK_ERROR", "The source response ended before its declared length.")
            return bytes(body)
        body.extend(chunk)
        if len(body) > limit:
            raise FetchError("RESPONSE_TOO_LARGE", "The source response exceeded the byte limit.")
    raise FetchError("TIMEOUT", "The source response exceeded the time limit.")


def access_error(response, limit, deadline, status):
    if response.headers.get_content_type() == "text/html":
        try:
            body = read_body(response, limit, deadline).decode("utf-8", errors="replace")
        except (FetchError, OSError, HTTPException):
            body = ""
        if has_captcha(body):
            return FetchError("CAPTCHA_REQUIRED", "The source explicitly requested a CAPTCHA.", http_status=status)
    return FetchError("ACCESS_DENIED", "The source denied automated access.", http_status=status)


def public_get(url, *, content_type, limit, opener=None, referer=None):
    with measure("robots_request" if urlsplit(url).path == "/robots.txt" else "source_request") as measurement:
        body = request_public_page(url, content_type=content_type, limit=limit, opener=opener, referer=referer)
        measurement["byte_length"] = len(body)
        return body


def public_form_post(url, fields, *, limit, opener, referer):
    with measure("source_request") as measurement:
        body = request_public_page(url, content_type="text/html", limit=limit, opener=opener,
                                   referer=referer, data=urlencode(fields).encode())
        measurement["byte_length"] = len(body)
        return body


def request_public_page(url, *, content_type, limit, opener, referer, data=None):
    allowed = {content_type} if isinstance(content_type, str) else set(content_type)
    headers = {
        "User-Agent": USER_AGENT,
        "Accept": ", ".join(sorted(allowed)),
        "Accept-Encoding": "identity",
    }
    if referer is not None:
        headers["Referer"] = referer
    if data is not None:
        headers["Content-Type"] = "application/x-www-form-urlencoded"
        parsed = urlsplit(url)
        headers["Origin"] = f"{parsed.scheme}://{parsed.netloc}"
    request = Request(url, headers=headers, data=data)
    if opener is None:
        opener = build_opener(ProxyHandler({}), HTTPSHandler(context=TLS_CONTEXT), NoRedirect())
    delays = DISCONNECT_BACKOFF if data is None else ()
    for attempt in range(len(delays) + 1):
        deadline = monotonic() + RESPONSE_TIMEOUT
        try:
            with opener.open(request, timeout=SOCKET_TIMEOUT) as response:
                if response.headers.get("CF-Mitigated", "").lower() == "challenge":
                    raise access_error(response, limit, deadline, response.status)
                if response.status != 200 or response.headers.get_content_type() not in allowed:
                    if response.headers.get_content_type() == "text/html":
                        body = read_body(response, min(limit, HTML_LIMIT), deadline)
                        if has_captcha(body.decode("utf-8", errors="replace")):
                            raise FetchError("CAPTCHA_REQUIRED", "The source explicitly requested a CAPTCHA.")
                    raise FetchError("UNEXPECTED_RESPONSE", "The source returned an unexpected response type.")
                return read_body(response, limit, deadline)
        except HTTPError as response:
            with response:
                status = response.code
                delay = retry_after(response.headers.get("Retry-After"))
                if status == 429 or (status == 503 and delay is not None):
                    raise FetchError(
                        "RATE_LIMITED", "The source requested a pause.",
                        http_status=status, retry_after_seconds=delay,
                    ) from None
                if status in {401, 403, 407, 451} or response.headers.get("CF-Mitigated", "").lower() == "challenge":
                    # A forbidden response alone is not evidence of a CAPTCHA.
                    raise access_error(response, limit, deadline, status) from None
                if 300 <= status < 400:
                    location = (response.headers.get("Location") or "").strip()
                    detail = (
                        "The official NIC portal redirected this request to its maintenance announcement."
                        if status in {301, 302, 303, 307, 308} and is_nic_maintenance_redirect(url, location)
                        else "The source moved the verified endpoint."
                    )
                    raise FetchError("REDIRECT_DISALLOWED", detail, http_status=status) from None
                raise FetchError(
                    "HTTP_ERROR", "The source returned an HTTP error.",
                    http_status=status, retry_after_seconds=delay,
                ) from None
        except (URLError, OSError, HTTPException) as error:
            if is_remote_disconnect(error) and attempt < len(delays):
                sleep(delays[attempt])
                continue
            if isinstance(error, ssl.SSLCertVerificationError) or isinstance(
                getattr(error, "reason", None), ssl.SSLCertVerificationError
            ):
                raise FetchError("TLS_VERIFICATION_FAILED", "The system did not trust the source TLS certificate.") from None
            if isinstance(error, TimeoutError) or isinstance(getattr(error, "reason", None), TimeoutError):
                raise FetchError("TIMEOUT", "The source response exceeded the time limit.") from None
            log.warning("Public source connection failed for %s (%s).", safe_target(url), error_type_name(error))
            raise FetchError("NETWORK_ERROR", "The source connection failed.") from None


def check_robots(url, robots_url):
    try:
        robots = public_get(robots_url, content_type="text/plain", limit=ROBOTS_LIMIT).decode("utf-8-sig")
    except UnicodeError:
        raise FetchError("ROBOTS_UNVERIFIED", "The source robots.txt could not be decoded.") from None
    except FetchError as error:
        if error.error_code == "HTTP_ERROR" and error.http_status in {404, 410}:
            # RFC 9309 permits access when the robots resource is unavailable.
            return
        if error.error_code in {"TIMEOUT", "NETWORK_ERROR", "RATE_LIMITED", "ACCESS_DENIED", "CAPTCHA_REQUIRED",
                                "AUTH_REQUIRED", "TLS_VERIFICATION_FAILED"} or (
            error.error_code == "HTTP_ERROR" and (error.http_status == 408 or (error.http_status or 0) >= 500)
        ):
            raise
        raise FetchError(
            "ROBOTS_UNVERIFIED", "The source robots.txt could not be verified.", http_status=error.http_status,
        ) from None
    if robots.lstrip().startswith("<"):
        raise FetchError("ROBOTS_UNVERIFIED", "The source robots.txt could not be verified.")

    # Merge groups with the same agent, then apply the longest matching rule.
    groups = []
    for raw_line in robots.splitlines():
        name, sep, value = raw_line.split("#", 1)[0].partition(":")
        if not sep:
            continue
        name, value = name.strip().lower(), value.strip()
        if name == "user-agent":
            if not groups or groups[-1][1]:
                groups.append(([], []))
            groups[-1][0].append(value.lower())
        elif groups and name in {"allow", "disallow", "crawl-delay", "request-rate"}:
            groups[-1][1].append((name, value))

    user_agent = USER_AGENT.split("/")[0].lower()
    rules = [rule for agents, rules in groups if user_agent in agents for rule in rules]
    if not any(user_agent in agents for agents, _ in groups):
        rules = [rule for agents, rules in groups if "*" in agents for rule in rules]
    parsed_url = urlsplit(url)
    path = parsed_url.path or "/"
    if parsed_url.query:
        path += f"?{parsed_url.query}"
    matches = []
    for directive, pattern in rules:
        if directive in {"crawl-delay", "request-rate"}:
            raise FetchError("ROBOTS_UNVERIFIED", "The source added a crawl rate rule that requires review.")
        if not pattern:
            continue
        if len(pattern) > 1024 or pattern.count("*") > 4:
            raise FetchError("ROBOTS_UNVERIFIED", "The source added a robots rule that requires review.")
        anchored = pattern.endswith("$")
        if anchored:
            pattern = pattern[:-1]
        expression = ".*".join(re.escape(quote(unquote(part), safe="/?:=&%;")) for part in pattern.split("*"))
        if re.match(expression + (r"\Z" if anchored else ""), path):
            matches.append((len(pattern), directive == "allow"))
    if matches and not max(matches)[1]:
        raise FetchError("ROBOTS_DISALLOWED", "The source robots.txt excludes this listing.")
