import pytest


@pytest.fixture
def anyio_backend():
    return "asyncio"


@pytest.fixture(autouse=True)
def private_cache(tmp_path, monkeypatch):
    """No test reads or writes the real cache or search history."""
    monkeypatch.setenv("XDG_CACHE_HOME", str(tmp_path / "cache"))
    monkeypatch.delenv("GERMAN_JOBS_COMPANIES", raising=False)
    monkeypatch.setattr("germany_jobs_mcp.http._last_request", {})  # no waiting for another test's request
