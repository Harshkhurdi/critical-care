"""Short-lived, local human-assisted Chromium sessions. No cookie or URL API."""

from dataclasses import dataclass, field
import json
import os
from pathlib import Path
import re
import subprocess
import threading
from time import monotonic
from urllib.parse import urlsplit
from uuid import UUID, uuid4

from .nic_organisations import SESSION_OPTIONAL_HOSTS
from .public_http import HTML_LIMIT, USER_AGENT, publisher_ca_pem
from .types import FetchError

SESSION_SECONDS = 150
HELPER = Path(__file__).with_suffix(".cjs")
_lock = threading.Lock()
_sessions = {}


@dataclass
class _Session:
    host: str
    id: UUID = field(default_factory=uuid4)
    state: str = "starting"
    detail: str = "Opening a temporary browser for the saved official listing."
    created: float = field(default_factory=monotonic)
    process: subprocess.Popen | None = None
    confirmed: bool = False

    def snapshot(self):
        return {"session_id": self.id, "state": self.state, "detail": self.detail}


def _read_message(process):
    line = process.stdout.readline(HTML_LIMIT * 2 + 1)
    if not line or len(line) > HTML_LIMIT * 2:
        raise FetchError("BROWSER_UNAVAILABLE", "The local browser closed or could not start. Use manual import.")
    message = json.loads(line)
    if message.get("error") == "expired":
        raise FetchError("SESSION_EXPIRED", "The browser session expired. The hold remains.")
    delay = message.get("delay")
    delay = delay if type(delay) is int and 0 <= delay <= 9_999_999_999 else None
    if message.get("error") == "rate":
        raise FetchError("RATE_LIMITED", "The publisher requested a pause.",
                         retry_after_seconds=1800 if delay is None else delay)
    if message.get("error") == "captcha":
        raise FetchError("CAPTCHA_REQUIRED", "The public listing still requires human verification.")
    if message.get("error") == "auth":
        raise FetchError("AUTH_REQUIRED", "The publisher requires authenticated access.",
                         http_status=message.get("status"), retry_after_seconds=delay)
    if message.get("error") == "denied":
        if message.get("challenge") and message.get("status") != 451:
            failure = FetchError("ACCESS_DENIED", "The publisher returned a protected challenge.",
                                 http_status=message.get("status"), retry_after_seconds=delay)
            failure.host_restriction = True
            raise failure
        if message.get("status") == 451:
            raise FetchError("LEGAL_ACCESS_DENIED", "The publisher returned a legal access restriction.", http_status=451, retry_after_seconds=delay)
        raise FetchError("ACCESS_DENIED", "The publisher denied access to this route.", http_status=403, retry_after_seconds=delay)
    if message.get("error") == "redirect":
        raise FetchError("REDIRECT_DISALLOWED", "The browser did not follow the publisher's redirect.")
    if message.get("error") == "tls":
        raise FetchError("TLS_VERIFICATION_FAILED", "The browser transport did not trust the publisher's TLS certificate.")
    if message.get("error") == "size":
        raise FetchError("RESPONSE_TOO_LARGE", "The assisted response exceeded its byte limit.")
    if message.get("error") == "layout":
        raise FetchError("PARSE_ERROR", "The approved listing was not visible in the browser.")
    if message.get("error") == "http":
        raise FetchError("HTTP_ERROR", "The public listing returned an HTTP error.")
    if message.get("error"):
        raise FetchError("BROWSER_UNAVAILABLE", "The approved listing could not be opened. Use manual import.")
    return message


def _run(session, config, finish):
    body = failure = None
    try:
        # Do not expose app credentials, debugger settings or TLS overrides to the helper.
        env = {key: os.environ[key] for key in ("PATH", "HOME", "LANG", "TMPDIR", "PLAYWRIGHT_BROWSERS_PATH")
               if key in os.environ}
        env["NODE_USE_SYSTEM_CA"] = "1"
        with subprocess.Popen(["node", str(HELPER)], env=env, stdin=subprocess.PIPE,
                              stdout=subprocess.PIPE, stderr=subprocess.DEVNULL) as process:
            watchdog = threading.Timer(SESSION_SECONDS + 15, process.kill)
            watchdog.start()
            try:
                process.stdin.write(json.dumps(config).encode() + b"\n")
                process.stdin.flush()
                if _read_message(process).get("state") != "waiting":
                    raise ValueError
                with _lock:
                    session.process = process
                    session.state = "waiting"
                    session.detail = ("Complete human verification in the local window within 150 seconds. "
                                      "Do not enter account credentials. Leave the selected listing open.")
                    if config.get("organisation"):
                        session.detail += f" Select the displayed tender count for {config['organisation']} manually."
                message = _read_message(process)
                if not session.confirmed or message.get("state") != "listing":
                    raise ValueError
                body = message["tables"].encode("utf-8")
            finally:
                with _lock:
                    session.process = None
                process.stdin.close()
                try:
                    process.wait(timeout=4)
                except subprocess.TimeoutExpired:
                    process.kill()
                watchdog.cancel()
    except FetchError as error:
        failure = error
    except Exception:
        failure = FetchError("BROWSER_UNAVAILABLE", "The temporary local browser was unavailable. Use manual import.")
    try:
        result = finish(body, failure)
        state = "validated" if result["validated"] else "failed"
        if result["error_code"] == "SESSION_EXPIRED":
            state = "expired"
        detail = result["detail"]
    except Exception:
        state, detail = "failed", "The local checkpoint could not be saved. No browser clearance was granted."
    with _lock:
        session.state, session.detail = state, detail


def start(host, page, robots, finish, *, organisation=None):
    # Only a reviewed PageSpec arrives here. No user-selected URLs, profiles,
    # browser arguments, arbitrary navigation or stored authentication state.
    if urlsplit(page.url).hostname != host:
        raise FetchError("UNSUPPORTED_ROUTE", "The listing does not match the reserved publisher.")
    # Send the verified bytes through the private pipe. Never pass a CA path,
    # other hosts' settings or a process-wide trust override to the browser.
    ca_pem = publisher_ca_pem(page.url)
    unrestricted_paths = not re.search(r"\bdisallow\s*:[ \t]*[^\s#]", robots or "", re.I)
    if organisation and not unrestricted_paths:
        # The selected count link is a session-bound URL discovered in memory.
        # Never extend an exact entry-page authorization to another robots scope.
        raise FetchError("ROBOTS_UNVERIFIED", "The organisation follow-up needs manual review of the publisher's access rules.")
    session = _Session(host)
    with _lock:
        for key, previous in list(_sessions.items()):
            if monotonic() - previous.created > 600:
                del _sessions[key]
        if sum(s.state in {"starting", "waiting"} for s in _sessions.values()) >= 2:
            raise FetchError("BROWSER_BUSY", "Finish an existing assisted session first.")
        _sessions[session.id] = session
    config = {
        "url": page.url, "home": page.key == "latest-home", "userAgent": USER_AGENT,
        "seconds": SESSION_SECONDS, "limit": HTML_LIMIT,
        "organisation": organisation,
        "optionalSession": host in SESSION_OPTIONAL_HOSTS,
        "publisherCA": {"host": host, "pem": ca_pem} if ca_pem else None,
        # On hosts with path exclusions, limit traffic to the preflighted URL.
        "staticAssets": unrestricted_paths,
    }
    threading.Thread(target=_run, args=(session, config, finish), name="assisted-listing", daemon=True).start()
    return session.snapshot()


def status(host, session_id, *, complete=False):
    with _lock:
        session = _sessions.get(session_id)
        if not session or session.host != host or monotonic() - session.created > 600:
            return None
        if complete and session.state == "waiting" and not session.confirmed and session.process is not None:
            session.confirmed = True
            session.detail = "Checking the displayed listing and closing the temporary browser."
            try:
                session.process.stdin.write(b'{"confirm":true}\n')
                session.process.stdin.flush()
            except (OSError, ValueError):
                pass  # The reader reports an interrupted or closed browser.
        return session.snapshot()
