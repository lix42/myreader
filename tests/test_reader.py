"""reader.py (0017): article extraction, resumability and the model call, with no network and no API key."""
from types import SimpleNamespace
from typing import Any

import pytest

import pipeline as pl
import reader

BODY = "The release adds view transitions across documents and ships a new compiler. " * 10


def test_article_text_prefers_article_and_drops_chrome():
    page = (f"<html><body><nav>Home Blog</nav><header>Site</header><script>var x=1</script>"
            f"<article><h1>Title</h1><p>{BODY}</p><aside>Subscribe!</aside></article>"
            f"<footer>(c) site</footer></body></html>")
    t = reader.article_text(page, 10_000)
    assert t.startswith("Title\nThe release adds")
    for junk in ("Home Blog", "Site", "var x", "Subscribe", "(c) site"): assert junk not in t


def test_article_text_falls_back_to_body_and_caps():
    page = f"<body><div><p>{BODY}</p></div><article>tiny</article></body>"
    t = reader.article_text(page, 50)
    assert t == BODY[:50]


@pytest.fixture
def cfg(monkeypatch):
    monkeypatch.setattr(reader, "CFG", {"model": "claude-haiku-5-5", "max_attempts": 2})


def test_todo_skips_done_and_permanent_failures(cfg):
    cands = [{"id": k} for k in "abcde"]
    done = {"a": {"ok": True, "summary": "s", "attempts": 1}, "b": {"ok": False, "error": "no_article", "attempts": 1},
            "c": {"ok": False, "error": "fetch", "attempts": 1}, "d": {"ok": False, "error": "fetch", "attempts": 2}}
    assert [c["id"] for c in reader.todo(cands, done)] == ["c", "e"]


class FakeClient:
    def __init__(self, text, stop="end_turn"):
        self.calls: list[dict] = []
        self.messages = self
        self.text, self.stop = text, stop

    def create(self, **kw):
        self.calls.append(kw)
        return SimpleNamespace(stop_reason=self.stop, content=[SimpleNamespace(type="thinking"), SimpleNamespace(type="text", text=self.text)])


def test_summarize_ok_and_markers(cfg):
    c = FakeClient("  Adds  cross-document view transitions.\nWorth a read. ")
    assert reader.summarize(c, "T", "text") == ("Adds cross-document view transitions. Worth a read.", None)
    kw = c.calls[0]
    assert kw["model"] == "claude-haiku-5-5" and "<article>\ntext\n</article>" in kw["messages"][0]["content"]
    assert reader.summarize(FakeClient("NO_ARTICLE"), "T", "x") == (None, "no_article")
    assert reader.summarize(FakeClient("", stop="refusal"), "T", "x") == (None, "refusal")


def test_read_one_never_returns_article_text(cfg, monkeypatch):
    monkeypatch.setattr(reader, "fetch_page", lambda u: (f"<article><p>{BODY}</p></article>", None))
    r = reader.read_one(FakeClient("Short summary."), {"id": "x", "url": "https://example.com/p", "titles": ["T"]})
    assert r == {"ok": True, "summary": "Short summary."}
    monkeypatch.setattr(reader, "fetch_page", lambda u: (None, "http_403"))
    assert reader.read_one(FakeClient("unused"), {"id": "x", "url": "u", "titles": []}) == {"ok": False, "error": "http_403"}


def test_read_summary_prefers_first_ok():
    read = {"a": {"ok": False, "error": "fetch"}, "b": {"ok": True, "summary": "from b"}, "c": {"ok": True, "summary": "from c"}}
    assert pl.read_summary(read, ["a", "b", "c"]) == "from b"
    assert pl.read_summary(read, ["z"]) is None


def test_api_key_prefers_own_variable_and_skips_empty():
    assert reader.api_key({"MYREADER_ANTHROPIC_API_KEY": "own", "ANTHROPIC_API_KEY": "std"}) == "own"
    assert reader.api_key({"MYREADER_ANTHROPIC_API_KEY": "", "ANTHROPIC_API_KEY": "std"}) == "std"
    assert reader.api_key({"ANTHROPIC_AUTH_TOKEN": "claude-code-own", "ANTHROPIC_API_KEY": ""}) is None
    assert reader.api_key({}) is None


def test_fetch_page_never_follows_a_redirect_into_a_subscription_link():
    import urllib.error
    import urllib.request
    h: Any = reader.SafeRedirect()  # no response body or real headers here
    req = urllib.request.Request("https://example.com/a")
    with pytest.raises(urllib.error.HTTPError):
        h.redirect_request(req, None, 302, "Found", {}, "https://react.statuscode.com/leave/abc")
    assert h.redirect_request(req, None, 302, "Found", {}, "https://example.com/b").full_url == "https://example.com/b"


def test_main_counts_this_runs_results(tmp_path, monkeypatch, capsys):
    pytest.importorskip("anthropic")
    monkeypatch.setattr(pl, "P", lambda *a: str(tmp_path.joinpath(*a)))
    monkeypatch.setenv("MYREADER_ANTHROPIC_API_KEY", "test")
    monkeypatch.setattr(reader, "read_one", lambda client, c: {"ok": True, "summary": "s"} if c["id"] == "a" else {"ok": False, "error": "http_404"})
    pl.jsave(pl.P("runs", pl.TODAY, "candidates.json"), [{"id": "a"}, {"id": "b"}])
    reader.main()
    out = capsys.readouterr().out
    assert "1 summarized, 1 failed of 2" in out and "(http_404 1)" in out
