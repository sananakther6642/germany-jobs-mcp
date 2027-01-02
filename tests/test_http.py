"""Tests for the HTTP helper (no network — monkey-patches urllib)."""

import ssl
import time
import urllib.error
import urllib.request
from concurrent.futures import ThreadPoolExecutor
from unittest.mock import MagicMock, patch

import pytest
import truststore

from germany_jobs_mcp import http
from germany_jobs_mcp.http import HttpError, _opener, _SafeRedirect, cache_age, fetch, is_allowed_host


# --- allowed-host list ---
@pytest.mark.parametrize(
    "url",
    [
        "https://www.arbeitnow.com/api/job-board-api",
        "https://boards-api.greenhouse.io/v1/boards/acme/jobs",
        "https://api.ashbyhq.com/posting-api/job-board/acme",
        "https://api.lever.co/v0/postings/acme?mode=json",
        "https://api.eu.lever.co/v0/postings/acme?mode=json",
        "https://acme.recruitee.com/api/offers/",
        "https://acme.jobs.personio.de/xml",
        "https://acme.jobs.personio.com/xml",
        "https://acme.teamtailor.com/jobs.rss",
        "https://englishjobs.de/jobs/python",
    ],
)
def test_allowed_host(url):
    assert is_allowed_host(url) is True


@pytest.mark.parametrize(
    "url",
    [
        "https://evil.com/steal",
        "https://example.org/jobs",
        "https://google.com",
        "http://boards-api.greenhouse.io/v1/boards/acme/jobs",  # http, not https
    ],
)
def test_blocked_host(url):
    assert is_allowed_host(url) is False


# --- blocked path enforcement (englishjobs clickout) ---
def test_blocked_path_raises():
    with pytest.raises(HttpError, match="blocked path"):
        fetch("https://englishjobs.de/clickout/123")


# --- size cap ---
def test_size_cap_raises():
    big = b"x" * (6 * 1024 * 1024)  # 6 MB > 5 MB cap

    class FakeResp:
        def read(self, n=-1):
            return big[:n] if n > 0 else big

        def __enter__(self):
            return self

        def __exit__(self, *a):
            pass

    with patch("germany_jobs_mcp.http._opener.open", return_value=FakeResp()):
        with pytest.raises(HttpError, match="too large"):
            fetch("https://www.arbeitnow.com/api/job-board-api")


# --- successful fetch ---
def test_fetch_success():
    payload = b'{"jobs": []}'

    class FakeResp:
        def read(self, n=-1):
            return payload

        def __enter__(self):
            return self

        def __exit__(self, *a):
            pass

    with patch("germany_jobs_mcp.http._opener.open", return_value=FakeResp()):
        result = fetch("https://www.arbeitnow.com/api/job-board-api")
    assert result == payload.decode()


# --- 429 raises HttpError with retry_after hint ---
def test_fetch_429_raises():
    err = urllib.error.HTTPError(url="", code=429, msg="Too Many Requests", hdrs=MagicMock(), fp=None)

    with patch("germany_jobs_mcp.http._opener.open", side_effect=err), patch("time.sleep"):
        with pytest.raises(HttpError) as exc_info:
            fetch("https://www.arbeitnow.com/api/job-board-api")
    assert exc_info.value.status == 429


@pytest.mark.parametrize(
    "target", ["https://evil.com/x", "https://api.lever.co/x", "https://englishjobs.de/clickout/1"]
)
def test_redirect_off_host_or_to_blocked_path_raises(target):
    req = urllib.request.Request("https://englishjobs.de/jobs/python")
    with pytest.raises(HttpError):
        _SafeRedirect().redirect_request(req, None, 302, "Found", {}, target)


def test_cache_avoids_second_request(tmp_path, monkeypatch):
    monkeypatch.setenv("XDG_CACHE_HOME", str(tmp_path))
    resp = MagicMock()
    resp.__enter__.return_value.read.return_value = b"hello"
    with patch("germany_jobs_mcp.http._opener.open", return_value=resp) as opened, patch("time.sleep"):
        url = "https://www.arbeitnow.com/api/job-board-api?page=1"
        assert fetch(url, ttl=60) == fetch(url, ttl=60) == "hello"
    assert opened.call_count == 1
    assert cache_age(url) >= 0


def test_certificates_are_checked_against_the_system_trust_store():
    (handler,) = [h for h in _opener.handlers if isinstance(h, urllib.request.HTTPSHandler)]
    context = handler._context
    assert isinstance(context, truststore.SSLContext)
    assert context.verify_mode == ssl.CERT_REQUIRED
    assert context.check_hostname is True


def test_extra_headers_are_sent_with_the_user_agent():
    response = MagicMock()
    response.__enter__.return_value.read.return_value = b"ok"
    with patch.object(_opener, "open", return_value=response) as opened:
        fetch("https://www.arbeitnow.com/x", headers={"X-API-Key": "abc"}, delay=0)
    sent = dict(opened.call_args.args[0].header_items())
    assert sent["X-api-key"] == "abc"
    assert "User-agent" in sent


def test_an_added_host_is_allowed(monkeypatch):
    monkeypatch.setattr("germany_jobs_mcp.http.ALLOWED_HOSTS", {"private.example"})
    assert is_allowed_host("https://private.example/x")


def _at_once(urls, delay):
    """Fetch the urls in parallel against a slow fake and return when each request started."""
    starts = []

    def slow(request, timeout):
        starts.append(time.monotonic())
        time.sleep(0.05)
        response = MagicMock()
        response.__enter__.return_value.read.return_value = b"hello"
        return response

    with patch.object(_opener, "open", slow), ThreadPoolExecutor(len(urls)) as pool:
        assert list(pool.map(lambda url: fetch(url, ttl=60, delay=delay), urls)) == ["hello"] * len(urls)
    return starts


def test_two_threads_on_one_host_keep_the_gap(monkeypatch):
    # a request just made: both threads have to wait, and must not wake at the same moment
    monkeypatch.setitem(http._last_request, "api.lever.co", time.monotonic())
    first, second = sorted(_at_once([f"https://api.lever.co/v0/postings/{slug}" for slug in ("one", "two")], delay=0.3))
    assert second - first >= 0.15  # without the booking it is about 0


def test_two_threads_asking_for_one_url_make_one_request():
    url = "https://www.arbeitnow.com/api/job-board-api?page=2"
    assert len(_at_once([url, url], delay=0)) == 1
