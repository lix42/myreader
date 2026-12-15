"""cloudstore._req retries Cloudflare throttling, 5xx and network errors with backoff under one process-wide deadline,
with no network: urlopen, sleep and the clock are faked."""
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
    """Queue of outcomes for urlopen (an exception to raise or a dict to return), the waits slept, a fake clock."""
    state: dict = {"outcomes": [], "calls": 0, "slept": [], "now": 0.0}
    def urlopen(req, timeout=None):
        state["calls"] += 1
        o = state["outcomes"].pop(0)
        if isinstance(o, Exception): raise o
        return Resp(json.dumps(o).encode())
    def sleep(s):
        state["slept"].append(s); state["now"] += s
    monkeypatch.setattr(cs.urllib.request, "urlopen", urlopen)
    monkeypatch.setattr(cs, "_sleep", sleep)
    monkeypatch.setattr(cs, "_clock", lambda: state["now"])
    monkeypatch.setattr(cs, "_deadline", None)
    return state


def test_retries_429_and_503_then_succeeds(fake):
    fake["outcomes"] = [http_error(429), http_error(503), {"success": True, "result": []}]
    assert cs._req("POST", "/d1/database/x/query", {"sql": "SELECT 1"}) == {"success": True, "result": []}
    assert fake["calls"] == 3 and len(fake["slept"]) == 2


def test_retries_network_errors(fake):
    fake["outcomes"] = [urllib.error.URLError("reset"), TimeoutError(), {"success": True}]
    assert cs._req("GET", "/x") == {"success": True}


def test_honours_retry_after_with_jitter(fake):
    fake["outcomes"] = [http_error(429, retry_after="7"), {"success": True}]
    cs._req("GET", "/x")
    assert 7.0 <= fake["slept"][0] <= 8.4


def test_one_deadline_for_the_whole_process(fake, monkeypatch):
    monkeypatch.setattr(cs, "RETRY_BUDGET", 20)
    fake["outcomes"] = [http_error(429, retry_after="12"), {"success": True},
                        http_error(429, retry_after="12")]
    cs._req("GET", "/a")  # first request spends 12-14.4 s of the 20 s budget
    with pytest.raises(SystemExit, match=r"HTTP 429 on GET /b: "):
        cs._req("GET", "/b")  # a second request can't wait another 12 s
    assert len(fake["slept"]) == 1


def test_gives_up_with_tries_in_message(fake, monkeypatch):
    monkeypatch.setattr(cs, "RETRY_BUDGET", 10)
    fake["outcomes"] = [http_error(429, retry_after="4")] * 5
    with pytest.raises(SystemExit, match=r"HTTP 429 on POST /d1/database/x/query after \d tries"):
        cs._req("POST", "/d1/database/x/query", {"sql": "SELECT 1"})


def test_500_retried_only_twice(fake):
    fake["outcomes"] = [http_error(500)] * 5
    with pytest.raises(SystemExit, match="HTTP 500 .* after 3 tries"):
        cs._req("GET", "/x")
    assert fake["calls"] == 3


def test_no_retry_for_auth_errors_or_when_disabled(fake):
    fake["outcomes"] = [http_error(403), http_error(429)]
    with pytest.raises(SystemExit, match="HTTP 403"):
        cs._req("GET", "/x")
    with pytest.raises(SystemExit, match="HTTP 429"):
        cs._req("POST", "/x", {"sql": "ALTER TABLE t ADD c"}, retry=False)
    assert fake["calls"] == 2 and fake["slept"] == []


def test_backoff_grows_is_capped_and_ignores_bad_headers():
    assert 1.5 <= cs._retry_wait(1) <= 2.5
    assert 6 <= cs._retry_wait(3) <= 10
    assert cs._retry_wait(10) <= 30 * 1.25
    for bad in ("bogus", "nan", "inf", "Wed, 21 Oct 2026 07:28:00 GMT"):
        assert cs._retry_wait(1, bad) <= 2.5
