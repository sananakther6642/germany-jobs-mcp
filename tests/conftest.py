import pytest


@pytest.fixture
def anyio_backend():
    return "asyncio"


@pytest.fixture(autouse=True)
def private_cache(tmp_path, monkeypatch):
    """No test reads or writes the real cache or search history."""
    monkeypatch.setenv("XDG_CACHE_HOME", str(tmp_path / "cache"))
    monkeypatch.setenv("XDG_CONFIG_HOME", str(tmp_path / "config"))
    monkeypatch.delenv("GERMAN_JOBS_COMPANIES", raising=False)
    monkeypatch.delenv("GERMAN_JOBS_PROFILE", raising=False)
    monkeypatch.delenv("GERMAN_JOBS_SEMANTIC", raising=False)
    monkeypatch.delenv("GERMAN_JOBS_GOOD_GERMAN", raising=False)
    monkeypatch.setenv("GERMAN_JOBS_WARMUP", "0")  # a started server must not go to the network
    monkeypatch.setattr("germany_jobs_mcp.http._last_request", {})  # no waiting for another test's request
