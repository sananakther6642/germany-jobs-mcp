"""HTTP helper: allowed-host enforcement, timeouts, retry on 429/5xx, size cap."""

from __future__ import annotations

import time
import urllib.error
import urllib.request
from urllib.parse import urlparse

from germany_jobs_mcp import __version__

_SIZE_CAP = 5 * 1024 * 1024  # 5 MB
_TIMEOUT = 20
_USER_AGENT = f"germany-jobs-mcp/{__version__} (+https://github.com/sananakther6642/germany-jobs-mcp)"

# Hosts we are allowed to contact (https only unless noted)
_ALLOWED_HOSTS: set[str] = {
    "www.arbeitnow.com",
    "boards-api.greenhouse.io",
    "api.ashbyhq.com",
    "api.lever.co",
    "eu.api.lever.co",
    "englishjobs.de",
}
# Wildcard suffixes: any subdomain of these is allowed
_ALLOWED_SUFFIXES: tuple[str, ...] = (
    ".recruitee.com",
    ".jobs.personio.de",
    ".jobs.personio.com",
)

# Paths that must never be fetched (enforced per host)
_BLOCKED_PATHS: dict[str, tuple[str, ...]] = {
    "englishjobs.de": (
        "/clickout/",
        "/clickout_alt/",
        "/subredirect/",
        "/clickredirect/",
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
    if host in _ALLOWED_HOSTS:
        return True
    return any(host.endswith(s) for s in _ALLOWED_SUFFIXES)


def _check_path(url: str) -> None:
    parsed = urlparse(url)
    host = parsed.netloc.lower()
    blocked = _BLOCKED_PATHS.get(host, ())
    if any(parsed.path.startswith(b) for b in blocked):
        raise HttpError(f"blocked path: {parsed.path}", status=None)


def fetch(url: str, *, retries: int = 1) -> str:
    """Fetch url and return decoded text.

    Raises HttpError on bad status, oversized response, or blocked host/path.
    Retries once on 5xx; raises immediately on 429.
    """
    if not is_allowed_host(url):
        raise HttpError(f"host not in allowlist: {urlparse(url).netloc}")
    _check_path(url)

    req = urllib.request.Request(url, headers={"User-Agent": _USER_AGENT})
    attempts = retries + 1
    last_err: Exception | None = None
    for attempt in range(attempts):
        try:
            with urllib.request.urlopen(req, timeout=_TIMEOUT) as resp:
                data = resp.read(_SIZE_CAP + 1)
                if len(data) > _SIZE_CAP:
                    raise HttpError(f"response too large (>{_SIZE_CAP} bytes): {url}")
                return data.decode("utf-8", errors="replace")
        except HttpError:
            raise
        except urllib.error.HTTPError as e:
            if e.code == 429:
                raise HttpError(f"rate limited (429): {url}", status=429) from e
            if e.code >= 500 and attempt < attempts - 1:
                time.sleep(2**attempt)
                last_err = e
                continue
            raise HttpError(f"HTTP {e.code}: {url}", status=e.code) from e
        except Exception as e:
            raise HttpError(f"request failed: {e}") from e
    raise HttpError(f"failed after {attempts} attempts") from last_err
