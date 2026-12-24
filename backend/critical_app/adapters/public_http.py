"""Bounded GETs for known public listing and robots.txt URLs."""

from contextlib import contextmanager
from contextvars import ContextVar
from datetime import datetime, timezone
from email.utils import parsedate_to_datetime
from hashlib import sha256
from html.parser import HTMLParser
from http.client import HTTPException, RemoteDisconnected
from http.cookiejar import CookieJar
import json
import logging
from math import ceil
import os
from pathlib import Path
from random import uniform
import re
import ssl
from time import monotonic, sleep
from urllib.error import HTTPError, URLError
from urllib.parse import quote, unquote, urlencode, urljoin, urlsplit
from urllib.request import (
    HTTPCookieProcessor, HTTPRedirectHandler, HTTPSHandler, ProxyHandler, Request, build_opener,
)
import zlib

import truststore

from critical_app.processing_metrics import measure

from .nic_endpoints import is_nic_maintenance_redirect
from .types import FetchError

log = logging.getLogger(__name__)

USER_AGENT = "CriticalCareTenderIntelligence/0.1"
SOCKET_TIMEOUT = 8
RESPONSE_TIMEOUT = 15
MAX_REDIRECTS = 3
REDIRECT_STATUSES = {301, 302, 303, 307, 308}
ROBOTS_LIMIT = 512_000
HTML_LIMIT = 2_000_000
DISCONNECT_BACKOFF = (0.3, 0.6, 1.0, 1.5)
GEM_DISCONNECT_BACKOFF = (0.4, 0.9, 1.7)
GEM_PDF = re.compile(
    r"https://bidplus\.gem\.gov\.in/(?:showbidDocument|showradocumentPdf|showdirectradocumentPdf)/[1-9][0-9]{0,17}"
)
TLS_CONTEXT = truststore.SSLContext(ssl.PROTOCOL_TLS_CLIENT)
_probe = ContextVar("single_listing_probe", default=None)
_robots_snapshot = ContextVar("robots_snapshot", default=None)
# A fallback must not broaden access under the last valid policy.
_last_policy = {}


@contextmanager
def single_listing_probe(url):
    """At most one robots request and one exact GET. Never replay a challenge."""
    token = _probe.set({url, urljoin(url, "/robots.txt")})
    try:
        yield
    finally:
        _probe.reset(token)


def _https_host(url):
    try:
        parsed = urlsplit(url)
        if (parsed.scheme == "https" and parsed.hostname and parsed.port in {None, 443}
                and parsed.username is None and parsed.password is None and not parsed.fragment
                and not re.search(r"[\\\x00-\x20\x7f]", url) and len(url) <= 8192):
            return parsed.hostname
    except ValueError:
        pass
    raise FetchError("UNSUPPORTED_ROUTE", "The public route must use a verified HTTPS origin.")


def publisher_ca_pem(url):
    """Extra roots require an exact host, an absolute PEM path and a pinned file digest."""
    host = _https_host(url)
    try:
        bundles = json.loads(os.environ.get("CRITICALCARE_CA_BUNDLES", "{}"))
        if not isinstance(bundles, dict):
            raise ValueError
        if host not in bundles:
            return None
        entry = bundles[host]
        path = Path(entry["path"])
        if not path.is_absolute() or not path.is_file() or path.is_symlink():
            raise ValueError
        with path.open("rb") as file:
            data = file.read(1_048_577)
        if len(data) > 1_048_576 or sha256(data).hexdigest() != entry["sha256"]:
            raise ValueError
        pem = data.decode("ascii")
        blocks = re.findall(r"-----BEGIN CERTIFICATE-----[A-Za-z0-9+/=\s]+-----END CERTIFICATE-----", pem)
        if not blocks or "".join(pem.split()) != "".join("".join(blocks).split()):
            raise ValueError
        verifier = ssl.SSLContext(ssl.PROTOCOL_TLS_CLIENT)
        verifier.load_verify_locations(cadata=pem)
        if verifier.cert_store_stats()["x509_ca"] != len(blocks):
            raise ValueError
        return pem
    except (KeyError, OSError, ValueError, TypeError, RecursionError):
        raise FetchError("TLS_VERIFICATION_FAILED", "The configured publisher CA bundle could not be verified.") from None


def tls_context_for(url):
    pem = publisher_ca_pem(url)
    if pem is None:
        return TLS_CONTEXT
    context = truststore.SSLContext(ssl.PROTOCOL_TLS_CLIENT)
    context.load_verify_locations(cadata=pem)
    context.verify_mode = ssl.CERT_REQUIRED
    context.check_hostname = True
    return context


TRANSIENT_DISCONNECTS = (RemoteDisconnected, ConnectionResetError)


def is_remote_disconnect(error) -> bool:
    return isinstance(error, TRANSIENT_DISCONNECTS) or isinstance(getattr(error, "reason", None), TRANSIENT_DISCONNECTS)


def wait_for_disconnect_retry(error, attempt, delays, deadline, *, jitter=False):
    if not is_remote_disconnect(error) or attempt >= len(delays):
        return False
    delay = delays[attempt]
    if jitter:
        delay *= uniform(0.8, 1.2)
    if monotonic() + delay >= deadline:
        return False
    sleep(delay)
    return True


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
    """Bound wire and decoded lengths even without Content-Length."""
    headers = response.headers
    if hasattr(headers, "get_all") and any(len(headers.get_all(key, [])) > 1
                                          for key in ("Content-Length", "Content-Encoding")):
        raise FetchError("UNEXPECTED_RESPONSE", "The source returned ambiguous response headers.")
    length = headers.get("Content-Length")
    if length is not None:
        if not re.fullmatch(r"[0-9]{1,10}", length) or headers.get("Transfer-Encoding"):
            raise FetchError("UNEXPECTED_RESPONSE", "The source sent an invalid content length.")
        length = int(length)
        if length > limit:
            raise FetchError("RESPONSE_TOO_LARGE", "The source response exceeded the byte limit.")
    encoding = headers.get("Content-Encoding", "identity").strip().lower()
    if encoding not in {"identity", "gzip", "deflate"}:
        raise FetchError("UNEXPECTED_RESPONSE", "The source returned an unsupported encoding.")

    body = bytearray()
    wire_size = 0
    decoder = None
    prefix = b""
    while monotonic() < deadline:
        chunk = response.read1(min(65_536, limit + 1 - wire_size))
        if monotonic() >= deadline:
            break
        if not chunk:
            if length is not None and wire_size != length:
                raise FetchError("NETWORK_ERROR", "The source response ended before its declared length.")
            if encoding != "identity" and (decoder is None or not decoder.eof):
                raise FetchError("UNEXPECTED_RESPONSE", "The source sent incomplete compressed data.")
            return bytes(body)
        wire_size += len(chunk)
        if wire_size > limit:
            raise FetchError("RESPONSE_TOO_LARGE", "The source response exceeded the byte limit.")
        if encoding != "identity":
            if decoder is None:
                chunk = prefix + chunk
                if len(chunk) < 2:
                    prefix = chunk
                    continue
                # Some publishers still send raw RFC 1951 deflate streams.
                wrapped = chunk[0] & 15 == 8 and int.from_bytes(chunk[:2], "big") % 31 == 0
                decoder = zlib.decompressobj(31 if encoding == "gzip" else 15 if wrapped else -15)
            try:
                chunk = decoder.decompress(chunk, limit + 1 - len(body))
            except zlib.error:
                raise FetchError("UNEXPECTED_RESPONSE", "The source sent invalid compressed data.") from None
            if decoder.unused_data:
                raise FetchError("UNEXPECTED_RESPONSE", "The compressed response contained trailing data.")
        body.extend(chunk)
        if len(body) > limit:
            raise FetchError("RESPONSE_TOO_LARGE", "The source response exceeded the byte limit.")
    raise FetchError("TIMEOUT", "The source response exceeded the time limit.")


def publisher_restriction(response, limit, deadline, status, delay):
    metadata = {"http_status": status, "retry_after_seconds": delay}
    if status == 451:
        error = FetchError("LEGAL_ACCESS_DENIED", "The publisher returned a legal access restriction.", **metadata)
        error.host_restriction = True
        return error
    if status in {401, 407}:
        return FetchError("AUTH_REQUIRED", "The publisher requires authenticated access.", **metadata)
    challenge = response.headers.get("CF-Mitigated", "").strip().lower() == "challenge"
    if challenge:
        error = FetchError("ACCESS_DENIED", "The publisher returned a protected challenge.", **metadata)
        error.host_restriction = True
        return error
    delayed = status == 200 and delay is not None
    if status != 403 and not delayed:
        return None
    if response.headers.get_content_type() == "text/html":
        try:
            body = read_body(response, min(limit, HTML_LIMIT), deadline).decode("utf-8", errors="replace")
        except (FetchError, OSError, HTTPException):
            body = ""
        if has_captcha(body):
            return FetchError("CAPTCHA_REQUIRED", "The source explicitly requested a CAPTCHA.", **metadata)
    if delayed:
        return FetchError("RATE_LIMITED", "The publisher requested a pause.", **metadata)
    return FetchError("ACCESS_DENIED", "The source denied automated access.", **metadata)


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


def _redirect_target(url, status, location, seen):
    maintenance = status in REDIRECT_STATUSES and is_nic_maintenance_redirect(url, location)
    detail = ("The official NIC portal redirected this request to its maintenance announcement."
              if maintenance else "The source moved the verified endpoint outside the permitted redirect chain.")
    try:
        target = urljoin(url, location)
        if (status in REDIRECT_STATUSES and location and not maintenance and not location.startswith("///")
                and _probe.get() is None and not re.search(r"[\\\x00-\x20\x7f]", location)
                and _https_host(target) == _https_host(url) and target not in seen and len(seen) <= MAX_REDIRECTS
                and not re.search(r"/(?:announcement|maintenance|login|signin|auth)(?:[./;]|$)",
                                  unquote(urlsplit(target).path), re.I)):
            return target
    except (ValueError, FetchError):
        pass
    raise FetchError("REDIRECT_DISALLOWED", detail, http_status=status) from None


def _opener_for(url, opener):
    context = tls_context_for(url)
    if opener is None:
        return build_opener(ProxyHandler({}), HTTPSHandler(context=context), NoRedirect())
    if context is TLS_CONTEXT:
        return opener
    # Session adapters use a dedicated cookie jar. Never mutate an existing
    # opener's TLS trust or copy a per-host root into another source's opener.
    cookies = [h for h in opener.handlers if isinstance(h, HTTPCookieProcessor)]
    isolated = build_opener(ProxyHandler({}), HTTPSHandler(context=context), NoRedirect(),
                            *(HTTPCookieProcessor(h.cookiejar) for h in cookies))
    isolated.addheaders = list(opener.addheaders)
    return isolated


def public_session():
    """A fresh in-memory cookie jar for one reviewed, same-publisher operation."""
    return build_opener(ProxyHandler({}), HTTPSHandler(context=TLS_CONTEXT), NoRedirect(),
                        HTTPCookieProcessor(CookieJar()))


def request_public_page(url, *, content_type, limit, opener, referer, data=None):
    host = _https_host(url)
    probe = _probe.get()
    if probe is not None:
        if data is not None or url not in probe:
            raise FetchError("UNSUPPORTED_ROUTE", "The listing check exceeded its approved request scope.")
        probe.remove(url)
    allowed = {content_type} if isinstance(content_type, str) else set(content_type)
    headers = {
        "User-Agent": USER_AGENT,
        "Accept": ", ".join(sorted(allowed)),
        "Accept-Encoding": "gzip, deflate",
        "Accept-Language": "en-IN, en;q=0.8",
    }
    if referer is not None:
        same_host = _https_host(referer) == host
        source = urlsplit(referer)
        # Keep session keys and query data out of request headers.
        headers["Referer"] = f"https://{source.netloc}" + (source.path if same_host else "/")
    if data is not None:
        headers["Content-Type"] = "application/x-www-form-urlencoded"
        headers["Origin"] = f"https://{urlsplit(url).netloc}"
    opener = _opener_for(url, opener)
    gem_document = data is None and GEM_PDF.fullmatch(url) is not None
    delays = ()
    if data is None and probe is None:
        delays = GEM_DISCONNECT_BACKOFF if gem_document else DISCONNECT_BACKOFF
    if gem_document:
        headers["Connection"] = "close"
    checking_robots = urlsplit(url).path == "/robots.txt"
    seen = {url}
    attempt = 0
    deadline = monotonic() + RESPONSE_TIMEOUT
    while monotonic() < deadline:
        request = Request(url, headers=headers, data=data)
        try:
            with opener.open(request, timeout=min(SOCKET_TIMEOUT, max(0.01, deadline - monotonic()))) as response:
                status = response.status
                delay = retry_after(response.headers.get("Retry-After"))
                restriction = publisher_restriction(response, limit, deadline, status, delay)
                if restriction:
                    raise restriction
                media_type = response.headers.get_content_type()
                unexpected = status != 200 or media_type not in allowed
                inspect_captcha = media_type == "text/html" and (unexpected or delay is not None or probe is not None)
                if unexpected and not inspect_captcha:
                    raise FetchError("UNEXPECTED_RESPONSE", "The source returned an unexpected response type.",
                                     http_status=status, retry_after_seconds=delay)
                body = read_body(response, min(limit, HTML_LIMIT) if unexpected else limit, deadline)
                if inspect_captcha and has_captcha(body.decode("utf-8", errors="replace")):
                    raise FetchError("CAPTCHA_REQUIRED", "The source explicitly requested a CAPTCHA.",
                                     http_status=status, retry_after_seconds=delay)
                if unexpected:
                    raise FetchError("UNEXPECTED_RESPONSE", "The source returned an unexpected response type.",
                                     http_status=status, retry_after_seconds=delay)
                return body
        except HTTPError as response:
            with response:
                status = response.code
                delay = retry_after(response.headers.get("Retry-After"))
                restriction = publisher_restriction(response, limit, deadline, status, delay)
                if restriction:
                    raise restriction from None
                if status == 429 or (status >= 500 and delay is not None):
                    raise FetchError(
                        "RATE_LIMITED", "The source requested a pause.",
                        http_status=status, retry_after_seconds=delay,
                    ) from None
                if 300 <= status < 400:
                    if data is not None or delay is not None:
                        raise FetchError("REDIRECT_DISALLOWED", "The source redirected a restricted request.",
                                         http_status=status, retry_after_seconds=delay) from None
                    url = _redirect_target(url, status, (response.headers.get("Location") or "").strip(), seen)
                    # Apply the exact policy used at preflight to every subsequent path.
                    snapshot = _robots_snapshot.get()
                    if not checking_robots and snapshot and snapshot[0] == host:
                        enforce_robots(url, snapshot[1])
                    seen.add(url)
                    continue
                if checking_robots and status >= 500 and _fallback_enabled(host):
                    body = read_body(response, ROBOTS_LIMIT, deadline).decode("utf-8-sig", errors="replace")
                    _check_fallback_body(body)
                raise FetchError(
                    "HTTP_ERROR", "The source returned an HTTP error.",
                    http_status=status, retry_after_seconds=delay,
                ) from None
        except (URLError, OSError, HTTPException) as error:
            if wait_for_disconnect_retry(error, attempt, delays, deadline, jitter=gem_document):
                attempt += 1
                continue
            if isinstance(error, ssl.SSLCertVerificationError) or isinstance(
                getattr(error, "reason", None), ssl.SSLCertVerificationError
            ):
                raise FetchError("TLS_VERIFICATION_FAILED", "The system did not trust the source TLS certificate.") from None
            if isinstance(error, TimeoutError) or isinstance(getattr(error, "reason", None), TimeoutError):
                raise FetchError("TIMEOUT", "The source response exceeded the time limit.") from None
            log.warning("Public source connection failed for %s (%s).", safe_target(url), error_type_name(error))
            raise FetchError("NETWORK_ERROR", "The source connection failed.") from None
    raise FetchError("TIMEOUT", "The source response exceeded the time limit.")


def _fallback_enabled(host):
    return host in {name.strip().lower() for name in os.environ.get("CRITICALCARE_ROBOTS_FALLBACK_HOSTS", "").split(",")}


def _check_fallback_body(body):
    if has_captcha(body):
        raise FetchError("CAPTCHA_REQUIRED", "The source robots request requires human verification.")
    if re.search(r"\b(?:access denied|forbidden|unauthori[sz]ed|authentication required|sign in|log in|captcha|"
                 r"too many requests|rate limit)\b|type\s*=\s*['\"]?password", body, re.I):
        raise FetchError("ACCESS_DENIED", "The publisher did not allow the robots request.")
    if re.search(r"\b(?:disallow|crawl-delay|request-rate)\b", body, re.I):
        raise FetchError("ROBOTS_UNVERIFIED", "An unreadable robots response contains access rules.")


def _robots_text(host, robots_url, *, strict=False):
    fallback = not strict and _fallback_enabled(host)
    types = {"text/plain", "text/html", "application/octet-stream"} if fallback else "text/plain"
    try:
        raw = public_get(robots_url, content_type=types, limit=ROBOTS_LIMIT)
    except FetchError as error:
        if error.error_code == "HTTP_ERROR" and error.http_status in {404, 410} and error.retry_after_seconds is None:
            return ""
        if (fallback and error.error_code == "HTTP_ERROR" and 500 <= (error.http_status or 0) < 600
                and error.retry_after_seconds is None and host in _last_policy):
            log.warning("Using configured robots fallback for %s after HTTP %s.", host, error.http_status)
            return _last_policy[host]
        if error.error_code in {"TIMEOUT", "NETWORK_ERROR", "RATE_LIMITED", "ACCESS_DENIED", "CAPTCHA_REQUIRED",
                                "AUTH_REQUIRED", "LEGAL_ACCESS_DENIED", "TLS_VERIFICATION_FAILED"} or (
            error.error_code == "HTTP_ERROR" and (error.http_status == 408 or (error.http_status or 0) >= 500)
        ):
            raise
        raise FetchError("ROBOTS_UNVERIFIED", "The source robots.txt could not be verified.",
                         http_status=error.http_status, retry_after_seconds=error.retry_after_seconds) from None
    body = raw.decode("utf-8-sig", errors="replace")
    lines = [line.split("#", 1)[0].strip() for line in body.splitlines()]
    malformed = (body.lstrip().startswith("<") or "\ufffd" in body or "\x00" in body
                 or any(lines) and not any(re.match(r"user-agent\s*:\s*\S+", line, re.I) for line in lines)
                 and not all(not line or line.lower().startswith("sitemap:") for line in lines))
    if any(re.match(r"(?:disallow|crawl-delay|request-rate)\b(?!\s*:)", line, re.I) for line in lines):
        raise FetchError("ROBOTS_UNVERIFIED", "The publisher returned an ambiguous access rule.")
    if malformed:
        if fallback:
            _check_fallback_body(body)
            if host in _last_policy:
                log.warning("Using configured robots fallback for %s after an unreadable response.", host)
                return _last_policy[host]
        raise FetchError("ROBOTS_UNVERIFIED", "The source robots.txt could not be verified.")
    if _fallback_enabled(host):
        _last_policy[host] = body
    return body


def check_robots(url, robots_url, *, strict=False):
    """Return the applicable rules for same-origin subrequests in the current operation."""
    host = _https_host(url)
    if host != _https_host(robots_url) or urlsplit(robots_url).path != "/robots.txt":
        raise FetchError("ROBOTS_UNVERIFIED", "The source robots URL does not match the requested host.")
    _robots_snapshot.set(None)
    try:
        robots = _robots_text(host, robots_url, strict=strict or _probe.get() is not None)
        enforce_robots(url, robots)
    except FetchError as error:
        # A refusal at the common policy endpoint isn't a listing-specific 403.
        error.host_restriction = True
        if error.error_code in {"HTTP_ERROR", "TLS_VERIFICATION_FAILED", "ACCESS_DENIED"}:
            status = f" (HTTP {error.http_status})" if error.http_status else ""
            error.args = (f"robots.txt{status}: {error}",)
        raise
    _robots_snapshot.set((host, robots))
    return robots


def enforce_robots(url, robots):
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
    path = quote(unquote(parsed_url.path or "/"), safe="/?:=&%;")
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
