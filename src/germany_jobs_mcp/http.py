"""HTTP helper: allowed-host enforcement, timeouts, retry on 429/5xx, size cap."""

from __future__ import annotations

import hashlib
import os
import ssl
import threading
import time
import urllib.error
import urllib.request
from pathlib import Path
from urllib.parse import urlparse

import truststore

from germany_jobs_mcp import __version__

_SIZE_CAP = 5 * 1024 * 1024  # 5 MB
_TIMEOUT = 20
_HOST_DELAY = 1.0  # seconds between requests to one host
_last_request: dict[str, float] = {}
_turns = threading.Lock()
_url_locks: dict[str, threading.Lock] = {}
_USER_AGENT = f"germany-jobs-mcp/{__version__} (+https://github.com/sananakther6642/germany-jobs-mcp)"

# Hosts we are allowed to contact (https only unless noted)
ALLOWED_HOSTS: set[str] = {
    "www.arbeitnow.com",
    "boards-api.greenhouse.io",
    "api.ashbyhq.com",
    "api.lever.co",
    "api.eu.lever.co",
    "englishjobs.de",
}
# Wildcard suffixes: any subdomain of these is allowed
_ALLOWED_SUFFIXES: tuple[str, ...] = (
    ".recruitee.com",
    ".jobs.personio.de",
    ".jobs.personio.com",
    ".teamtailor.com",
)

# Paths that must never be fetched (enforced per host)
_BLOCKED_PATHS: dict[str, tuple[str, ...]] = {
    "englishjobs.de": (
        "/clickout/",
        "/clickout_alt/",
        "/subredirect/",
        "/clickredirect/",
        "/inboud/",
        "/_debug/",
        "/_verify/",
        "/_session_verify/",
    ),
}


class HttpError(Exception):
    def __init__(self, message: str, status: int | None = None):
        super().__init__(message)
        self.status = status


def is_allowed_host(url: str) -> bool:
    """Return True iff the URL is https and targets an allowed host."""
    parsed = urlparse(url)
    if parsed.scheme != "https":
        return False
    host = parsed.netloc.lower()
    if host in ALLOWED_HOSTS:
        return True
    return any(host.endswith(s) for s in _ALLOWED_SUFFIXES)


def _check_path(url: str) -> None:
    parsed = urlparse(url)
    host = parsed.netloc.lower()
    blocked = _BLOCKED_PATHS.get(host, ())
    if any(parsed.path.startswith(b) for b in blocked):
        raise HttpError(f"blocked path: {parsed.path}", status=None)


class _SafeRedirect(urllib.request.HTTPRedirectHandler):
    def redirect_request(self, req, fp, code, msg, headers, newurl):
        if not is_allowed_host(newurl) or urlparse(newurl).netloc != urlparse(req.full_url).netloc:
            raise HttpError(f"redirect to another host refused: {urlparse(newurl).netloc}")
        _check_path(newurl)
        return super().redirect_request(req, fp, code, msg, headers, newurl)


# the operating system's trust store: some Python builds read a CA bundle that lacks newer roots
_tls = truststore.SSLContext(ssl.PROTOCOL_TLS_CLIENT)
_opener = urllib.request.build_opener(urllib.request.HTTPSHandler(context=_tls), _SafeRedirect)


def cache_dir() -> Path:
    return Path(os.environ.get("XDG_CACHE_HOME") or Path.home() / ".cache") / "germany-jobs-mcp"


def write_file(path: Path, text: str) -> None:
    """Write a cache file in one step. Does nothing if it cannot: everything cached is optional."""
    try:
        path.parent.mkdir(parents=True, exist_ok=True)
        tmp = path.with_suffix(f".{os.getpid()}.tmp")
        tmp.write_text(text, encoding="utf-8")
        tmp.replace(path)
    except OSError:
        pass


def _cache_file(url: str) -> Path:
    return cache_dir() / hashlib.sha256(url.encode()).hexdigest()


def cache_age(url: str) -> int | None:
    """Seconds since url was cached, or None."""
    try:
        return max(0, int(time.time() - _cache_file(url).stat().st_mtime))
    except OSError:
        return None


def fetch(
    url: str,
    *,
    retries: int = 1,
    ttl: int = 0,
    delay: float = _HOST_DELAY,
    max_bytes: int = _SIZE_CAP,
    headers: dict[str, str] | None = None,
) -> str:
    """Fetch url and return decoded text.

    Raises HttpError on bad status, oversized response, or blocked host/path.
    Retries once on 429 and 5xx. With ttl > 0 the response is cached on disk for that many seconds.
    """
    if not is_allowed_host(url):
        raise HttpError(f"host not in allowlist: {urlparse(url).netloc}")
    _check_path(url)

    # a second caller waits and then reads the cache, instead of asking again
    # ponytail: one lock per URL, kept for the life of the process; processes do not share it
    with _url_locks.setdefault(url, threading.Lock()):
        return _cached_or_requested(url, retries, ttl, delay, max_bytes, headers)


def _cached_or_requested(
    url: str, retries: int, ttl: int, delay: float, max_bytes: int, headers: dict[str, str] | None
) -> str:
    age = cache_age(url)
    if ttl and age is not None and age < ttl:
        return _cache_file(url).read_text(encoding="utf-8")

    host = urlparse(url).netloc
    req = urllib.request.Request(url, headers={"User-Agent": _USER_AGENT, **(headers or {})})
    attempts = retries + 1
    last_err: Exception | None = None
    for attempt in range(attempts):
        with _turns:  # book the turn before waiting for it, so two threads never get the same one
            turn = _last_request[host] = max(time.monotonic(), _last_request.get(host, 0) + delay)
        time.sleep(max(0.0, turn - time.monotonic()))
        try:
            with _opener.open(req, timeout=_TIMEOUT) as resp:
                data = resp.read(max_bytes + 1)
                if len(data) > max_bytes:
                    raise HttpError(f"response too large (>{max_bytes} bytes): {url}")
                text = data.decode("utf-8", errors="replace")
            if ttl:
                write_file(_cache_file(url), text)
            return text
        except HttpError:
            raise
        except urllib.error.HTTPError as e:
            if (e.code == 429 or e.code >= 500) and attempt < attempts - 1:
                time.sleep(2**attempt)
                last_err = e
                continue
            raise HttpError(f"HTTP {e.code}: {url}", status=e.code) from e
        except Exception as e:
            raise HttpError(f"request failed: {e}") from e
    raise HttpError(f"failed after {attempts} attempts") from last_err
