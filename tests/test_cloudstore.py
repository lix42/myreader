"""cloudstore._req retries Cloudflare throttling and 5xx with backoff, with no network: urlopen and sleep are faked."""
import io
import json
import urllib.error

import pytest

import cloudstore as cs


class Resp(io.BytesIO):
    def __enter__(self): return self
    def __exit__(self, *a): return False


def http_error(code, retry_after=None):
    hdrs = {"Retry-After": retry_after} if retry_after else {}
    body = io.BytesIO(json.dumps({"success": False, "errors": [{"code": 971}]}).encode())
    return urllib.error.HTTPError("https://api.cloudflare.com/x", code, "err", hdrs, body)  # type: ignore[arg-type]


@pytest.fixture
def fake(monkeypatch):
    """Queue of outcomes for urlopen (an exception to raise or a dict to return), and the waits slept."""
    state: dict = {"outcomes": [], "calls": 0, "slept": []}
    def urlopen(req, timeout=None):
        state["calls"] += 1
        o = state["outcomes"].pop(0)
        if isinstance(o, Exception): raise o
        return Resp(json.dumps(o).encode())
    monkeypatch.setattr(cs.urllib.request, "urlopen", urlopen)
    monkeypatch.setattr(cs, "_sleep", lambda s: state["slept"].append(s))
    return state


def test_retries_429_then_succeeds(fake):
    fake["outcomes"] = [http_error(429), http_error(503), {"success": True, "result": []}]
    assert cs._req("POST", "/d1/database/x/query", {"sql": "SELECT 1"}) == {"success": True, "result": []}
    assert fake["calls"] == 3 and len(fake["slept"]) == 2


def test_honours_retry_after(fake):
    fake["outcomes"] = [http_error(429, retry_after="7"), {"success": True}]
    cs._req("GET", "/x")
    assert fake["slept"] == [7.0]


def test_gives_up_when_budget_spent(fake, monkeypatch):
    monkeypatch.setattr(cs, "RETRY_BUDGET", 10)
    fake["outcomes"] = [http_error(429, retry_after="6")] * 5
    with pytest.raises(SystemExit, match=r"HTTP 429 on POST /d1/database/x/query after 2 tries"):
        cs._req("POST", "/d1/database/x/query", {"sql": "SELECT 1"})
    assert fake["slept"] == [6.0]


def test_does_not_retry_auth_errors(fake):
    fake["outcomes"] = [http_error(403)]
    with pytest.raises(SystemExit, match="HTTP 403"):
        cs._req("GET", "/x")
    assert fake["calls"] == 1 and fake["slept"] == []


def test_backoff_grows_and_is_capped():
    assert 1.5 <= cs._retry_wait(1) <= 2.5
    assert 6 <= cs._retry_wait(3) <= 10
    assert cs._retry_wait(10) <= 30 * 1.25
    assert cs._retry_wait(1, "bogus") <= 2.5
