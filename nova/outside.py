"""A credentialed client for an outside service's JSON API, for reviewed module code (ACTIONS, TICKS, PROVIDERS).

Nothing else in Nova speaks to an outside service with a credential: ``nova/internet.py`` is for a web agent (GET only,
no credentials) and ``nova/mcp_client.py`` speaks only MCP. This module is pure (no hub imports) and builds beside
``internet.py``: its address rules, its pinned connection and its capped read, not its fixed GET.

    svc = Service("https://api.example.com/v1", read_env="EXAMPLE_READ", write_env="EXAMPLE_WRITE")
    status, headers, data = svc.get("/things", {"since": "2026-01-01"}, etag=last_etag)   # data is None on a 304
    status, headers, data = svc.post("/things/7/notes", {"text": "..."})

    stats = Service("https://stats.example.org/api", public=True)   # a public service: no key, GET only

What it holds to, for every call:

* https only, and only public addresses (``internet._check``: the name is looked up once and the connection goes to an
  address that was checked, so there is no rebinding window). Plain http is reachable only through the test hooks
  (``internet._TEST_REACHABLE``, which ``mcp_client._allow_for_tests`` also sets): a Python name no configuration
  reaches.
* The request goes to ``base``'s host and nowhere else: ``path`` is joined under ``base`` (no absolute address, no
  ``..``) and a redirect is never followed, so a credential is never sent anywhere a reviewer did not read.
* The credential is the value of the environment variable the module NAMES (``read_env`` for a GET, ``write_env`` for a
  POST), sent as a bearer to that host only. A POST uses ``write_env`` alone and never falls back to the read token.
  A variable that is not named or not set is :class:`Unset`, said in words, and nothing is sent: never an
  unauthenticated call, unless the module says the service is ``public``, which is read only: a GET sends no
  Authorization header at all (no variable is named or read), a POST is :class:`Blocked`, and naming a variable for
  a public service is refused.
* JSON only, at most 2 MB of it, and one deadline of 15 seconds for the whole call.
* ``etag`` sends ``If-None-Match``; a 304 comes back as ``(304, headers, None)``.
* Nothing secret is in an exception's words: not the token, not a header value (a message the service sent back is
  cleaned of the token, cut short, and is the service's own words, not data Nova trusts).
"""

from __future__ import annotations

import http.client
import json
import os
import re
import socket
import ssl
from datetime import datetime, timedelta, timezone
from email.utils import parsedate_to_datetime
from urllib.parse import unquote, urlencode, urlsplit

from . import internet

DEADLINE = 15.0  # seconds for the whole call, name lookup to last byte
MAX_BYTES = 2_000_000  # a reply bigger than this is refused
MAX_ERROR = 65_536  # how much of a failure's body is read to find the service's words
MAX_WORDS = 300  # characters of the service's own words kept in a Refused
USER_AGENT = "Nova-outside/1"
_ENV_NAME = re.compile(r"[A-Za-z_][A-Za-z0-9_]*\Z")
_TOKEN = re.compile(r"[\x21-\x7e]+\Z")  # printable ASCII, no spaces: what can ride in a header without being altered
_CONTROL = re.compile(r"[\x00-\x1f\x7f]")
_ETAG = re.compile(r"[\x20-\x7e]+\Z")


class Unset(Exception):
    """The environment variable the module named for the call's credential is not named, or not set."""


class Blocked(Exception):
    """The address is not allowed: not https, a private address, a base or path that is not a plain one."""


class Refused(Exception):
    """The service answered 4xx or 5xx. ``status`` is its code, ``message`` its own words (cleaned, cut short)."""

    def __init__(self, status: int, message: str = ""):
        self.status, self.message = int(status), message
        super().__init__(f"the service refused it (HTTP {self.status})" + (f": {message}" if message else ""))


class RateLimited(Exception):
    """The service says to wait. ``until`` is the time (aware, UTC) it gives for trying again."""

    def __init__(self, until: datetime):
        self.until = until
        super().__init__(f"the service is rate limiting this client until {until.strftime('%Y-%m-%d %H:%M:%S')} UTC")


class Failed(Exception):
    """The call was allowed but did not work: the network, the deadline, a reply that is not JSON or is too large."""


def _scrub(text, *secrets: str) -> str:
    """``text`` as plain words: control characters gone, any secret held replaced, cut short."""
    out = _CONTROL.sub(" ", str(text))
    for s in secrets:
        if s:
            out = out.replace(s, "***")
    return out.strip()[:MAX_WORDS]


def _token(env: str | None, what: str) -> str:
    """The value of the environment variable named ``env`` (the call's credential), or :class:`Unset` in words."""
    if not env:
        raise Unset(f"no environment variable is named for {what}, so nothing was sent")
    if not isinstance(env, str) or not _ENV_NAME.match(env):
        raise Unset(f"{what} names {str(env)[:40]!r}, which is not the name of an environment variable")
    value = os.environ.get(env, "").strip()
    if not value:
        raise Unset(f"the environment variable {env}, named for {what}, is not set, so nothing was sent")
    if not _TOKEN.match(value):
        raise Unset(f"the environment variable {env}, named for {what}, does not hold a usable token, so nothing "
                    f"was sent")
    return value


class Service:
    """One outside service: its ``base`` address and the NAMES of the environment variables holding its tokens.
    ``public=True`` is a service with no key (a public JSON API): read only, a GET carries no Authorization header,
    a POST is :class:`Blocked`, and it takes no variable names. Every other rule holds in both modes."""

    def __init__(self, base: str, read_env: str | None = None, write_env: str | None = None, *, public: bool = False):
        if public and (read_env or write_env):
            raise Blocked("a public service has no key, so no environment variable is named for it: leave read_env "
                          "and write_env out, or leave public out")
        self._public = bool(public)
        if not isinstance(base, str) or not base.strip():
            raise Blocked("no address is given for the service")
        base = base.strip()
        try:
            scheme, host, port, _target, _literal = internet._split(base)
        except internet.Blocked as exc:
            raise Blocked(str(exc)) from None
        parts = urlsplit(base)
        if parts.query or parts.fragment or ";" in parts.path:
            raise Blocked("the service's address is a host and an optional path, with no query or fragment")
        self._scheme, self._host, self._port = scheme, host, port
        default = 443 if scheme == "https" else 80
        self._netloc = (f"[{host}]" if ":" in host else host) + ("" if port == default else f":{port}")
        self._root = _plain_path(parts.path or "").rstrip("/")
        self._read_env, self._write_env = read_env, write_env
        for name, what in ((read_env, "reading"), (write_env, "writing")):
            if name and (not isinstance(name, str) or not _ENV_NAME.match(name)):
                raise Unset(f"the variable named for {what} is not the name of an environment variable")

    # ------------------------------------------------------------------------------------------ the two calls
    def get(self, path: str, params: dict | None = None, etag: str | None = None) -> tuple[int, dict, object]:
        """GET ``path`` under the base, with the read token (none for a public service). ``(status, headers, parsed JSON)``; ``(304, headers,
        None)`` when ``etag`` still holds."""
        return self._call("GET", path, params, None, self._read_env, "reading", etag)

    def post(self, path: str, body: dict, only: str | None = None) -> tuple[int, dict, object]:
        """POST ``body`` as JSON to ``path`` under the base, with the write token alone: never the read one.
        ``only``: a regular expression the path (as under the base, with its leading slash, no query) must match in
        full, checked before anything is sent: a second guard that pins a post to one kind of address."""
        if self._public:
            raise Blocked("a public service is read only: nothing was sent")
        if not isinstance(body, dict):
            raise Failed("the body of a post is a table of values")
        if only is not None:
            try:
                fits = re.fullmatch(only, "/" + str(path).strip().lstrip("/"))
            except (re.error, TypeError):
                raise Blocked("the pattern a post is limited to is not a regular expression") from None
            if not fits:
                raise Blocked("this address is not one this post is allowed to go to, so nothing was sent")
        return self._call("POST", path, None, body, self._write_env, "writing", None)

    # -------------------------------------------------------------------------------------------- one call
    def _url(self, path: str, params: dict | None) -> str:
        """The address of ``path`` under the base: the base's own scheme and host, a path with nothing in it that
        could leave it."""
        if not isinstance(path, str) or not path.strip():
            raise Blocked("no path is given")
        path = path.strip()
        if "://" in path or path.startswith("//") or "\\" in path or "?" in path or "#" in path:
            raise Blocked("a path goes under the service's address: no other address, query or fragment in it")
        if _CONTROL.search(path) or " " in path:
            raise Blocked("a path with spaces or control characters is refused")
        tail = _plain_path("/" + path.lstrip("/"))
        query = ""
        if params:
            if not isinstance(params, dict):
                raise Failed("the query is a table of values")
            pairs = [(str(k), str(v)) for k, v in params.items() if v is not None]
            query = "?" + urlencode(pairs)
        return f"{self._scheme}://{self._netloc}{self._root}{tail}{query}"

    def _call(self, method: str, path: str, params, body, env, what: str, etag) -> tuple[int, dict, object]:
        if self._scheme != "https" and (self._host, self._port) not in internet._TEST_REACHABLE:
            raise Blocked("only https is used for an outside service")
        url = self._url(path, params)
        if etag is not None and (not isinstance(etag, str) or not _ETAG.match(etag)):
            raise Failed("the etag is not one a header can carry")
        token = "" if self._public else _token(env, f"{what} {self._host}")  # before anything is looked up or sent
        data = None
        if body is not None:
            try:
                data = json.dumps(body, separators=(",", ":")).encode("utf-8")
            except (TypeError, ValueError):
                raise Failed("the body is not JSON") from None
        guard = internet._Guard(DEADLINE)
        idle = min(internet.IDLE, DEADLINE)
        conn = None
        try:
            try:
                scheme, host, port, target, addresses = internet._check(url, {}, timeout=max(0.5, guard.left()))
            except internet.Blocked as exc:
                raise Blocked(_scrub(exc, token)) from None
            except internet.Failed as exc:
                raise Failed(_scrub(exc, token)) from None
            if (host, port) != (self._host, self._port):  # cannot happen (the url is built from the base); belt and braces
                raise Blocked("the address is not the service's")
            cls = internet._Secure if scheme == "https" else internet._Plain
            conn = cls(host, port, addresses, guard, idle)
            try:
                conn.putrequest(method, target, skip_host=True, skip_accept_encoding=True)
                conn.putheader("Host", self._netloc)
                conn.putheader("User-Agent", USER_AGENT)
                conn.putheader("Accept", "application/json")
                conn.putheader("Accept-Encoding", "identity")
                conn.putheader("Connection", "close")
                if token:
                    conn.putheader("Authorization", f"Bearer {token}")
                if etag:
                    conn.putheader("If-None-Match", etag)
                if data is not None:
                    conn.putheader("Content-Type", "application/json")
                    conn.putheader("Content-Length", str(len(data)))
                conn.endheaders(data)
                resp = conn.getresponse()
                status = resp.status
                headers = {k.lower(): v for k, v in resp.getheaders()}
                if status == 304:
                    return 304, headers, None
                if 300 <= status < 400:  # never followed: it would carry the credential somewhere unread
                    raise Failed(f"the service answered with a redirect (HTTP {status}), which is not followed")
                if status >= 400:
                    raw, _more = internet._read(resp, MAX_ERROR, guard)
                    raise self._refusal(status, headers, raw, token)
                length = headers.get("content-length", "")
                if length.isdigit() and int(length) > MAX_BYTES:
                    raise Failed("the reply is larger than the 2 MB allowed")
                raw, truncated = internet._read(resp, MAX_BYTES, guard)
                if truncated:
                    raise Failed("the reply is larger than the 2 MB allowed")
                return status, headers, _parsed(raw, headers)
            except (Blocked, Failed, Refused, RateLimited, internet.Failed, internet.Blocked) as exc:
                if isinstance(exc, internet.Failed):
                    raise Failed(_scrub(exc, token)) from None
                if isinstance(exc, internet.Blocked):
                    raise Blocked(_scrub(exc, token)) from None
                raise
            except (OSError, http.client.HTTPException, ValueError) as exc:
                # never ``str(exc)`` of a request that carried a header: a bad header value is quoted by the library
                if guard.timed_out:
                    raise Failed(f"timed out after {DEADLINE:g} s") from None
                if isinstance(exc, socket.timeout):
                    raise Failed(f"timed out: the service sent nothing for {idle:g} s") from None
                if isinstance(exc, ssl.SSLCertVerificationError):
                    raise Failed(f"the certificate of {host} is not valid") from None
                raise Failed(f"the call failed ({type(exc).__name__})") from None
        finally:
            if conn is not None:
                conn.close()
            guard.done()

    @staticmethod
    def _refusal(status: int, headers: dict, raw: bytes, token: str) -> Exception:
        """What a 4xx or 5xx says: a wait (:class:`RateLimited`) when the service says so, else :class:`Refused`."""
        until = _wait_until(status, headers)
        if until is not None:
            return RateLimited(until)
        words = ""
        try:
            doc = json.loads(raw.decode("utf-8", "replace")) if raw else None
        except ValueError:
            doc = None
        if isinstance(doc, dict) and isinstance(doc.get("message"), str):
            words = _scrub(doc["message"], token)
        return Refused(status, words)


# ------------------------------------------------------------------------------------------------------ helpers
def _plain_path(path: str) -> str:
    """``path`` as segments with nothing that climbs or hides (``..``, ``.``, an encoded slash or dot), or Blocked."""
    if not path:
        return ""
    for seg in path.split("/"):
        low = unquote(seg)
        if low in ("..", ".") or "/" in low or "\\" in low or _CONTROL.search(low):
            raise Blocked("a path with '..', '.', or an encoded separator in it is refused")
    return path


def _parsed(raw: bytes, headers: dict):
    """The body as JSON, or None for an empty one; anything else is :class:`Failed`."""
    if not raw.strip():
        return None
    ctype = headers.get("content-type", "").split(";")[0].strip().lower()
    if ctype != "application/json" and not ctype.endswith("+json"):
        raise Failed("the service did not answer in JSON")
    try:
        return json.loads(raw.decode("utf-8"))
    except (UnicodeDecodeError, ValueError):
        raise Failed("the reply is not valid JSON") from None


def _wait_until(status: int, headers: dict) -> datetime | None:
    """When a service that says to wait (a 429, or a 403 with ``Retry-After`` or an exhausted limit) allows another
    try, else None. ``Retry-After`` is seconds or a date; ``X-RateLimit-Reset`` is a moment, in epoch seconds."""
    if status not in (403, 429):
        return None
    now = datetime.now(timezone.utc)
    after = headers.get("retry-after", "").strip()
    when = None
    if after.isdigit():
        when = now + timedelta(seconds=min(int(after), 86_400))
    elif after:
        try:
            when = parsedate_to_datetime(after)
            when = when if when.tzinfo else when.replace(tzinfo=timezone.utc)
        except (TypeError, ValueError):
            when = None
    if when is None and headers.get("x-ratelimit-remaining", "").strip() == "0":
        reset = headers.get("x-ratelimit-reset", "").strip()
        if reset.isdigit():
            when = datetime.fromtimestamp(min(int(reset), int(now.timestamp()) + 86_400), timezone.utc)
    if when is None and status == 429:
        when = now + timedelta(seconds=60)
    if when is None and status == 403 and after:  # a Retry-After that cannot be read still says to wait
        when = now + timedelta(seconds=60)
    return when
