from datetime import timedelta

import pytest

import pipeline as pl


@pytest.mark.parametrize("raw, want", [
    ("https://www.Example.com/post/", "https://example.com/post"),
    ("http://example.com:8080/a//", "https://example.com/a"),
    ("https://example.com/a?utm_source=x&id=3&ref=hn", "https://example.com/a?id=3"),
    ("https://example.com/a?fbclid=1&utm_medium=email", "https://example.com/a"),
    ("https://example.com/a#section", "https://example.com/a"),
    ("https://example.com/a?x=1&amp;utm_source=y", "https://example.com/a?x=1"),
    ("  https://example.com/  ", "https://example.com"),
    ("https://open.substack.com/pub/someone/p/a-post?r=abc", "https://someone.substack.com/p/a-post"),
])
def test_canon_normalizes(raw, want):
    assert pl.canon(raw) == want


@pytest.mark.parametrize("raw", ["mailto:a@b.c", "ftp://example.com/x", "/relative/path", "", "https://"])
def test_canon_rejects_non_web_urls(raw):
    assert pl.canon(raw) is None


def test_canon_is_idempotent():
    u = pl.canon("https://www.example.com/a/?utm_campaign=x&q=1")
    assert u and pl.canon(u) == u


@pytest.mark.parametrize("url, want", [
    ("https://www.blog.example.com/2026/post", "blog.example.com"),
    ("https://github.com/vitejs/vite/releases/tag/v8", "github.com/vitejs/vite"),
    ("https://github.com/vitejs", None),  # too few segments to name a repo
    ("https://medium.com/@Someone/a-post", "medium.com/@someone"),
    ("https://someone.github.io/post", "someone.github.io"),  # 0 segments: the host is the author
    ("https://news.ycombinator.com/item?id=1", None),  # aggregator
    ("https://t.co/abc", None),
    ("", None),
])
def test_origin_key(src_cfg, url, want):
    assert pl.origin_key(url) == want


def test_is_social(src_cfg):
    assert pl.is_social("bsky.app/profile/someone")
    assert pl.is_social("x.com")
    assert not pl.is_social("example.com")
    assert not pl.is_social(None)


def test_is_primary(sig_cfg):
    assert pl.is_primary("https://react.dev/blog/2026/react-20")
    assert pl.is_primary("https://www.webkit.org/blog/1")
    assert pl.is_primary("https://github.com/facebook/react/releases/tag/v20")
    assert not pl.is_primary("https://github.com/facebook/react/issues/1")
    assert not pl.is_primary("https://notreact.dev/")


def test_skip_url(sig_cfg):
    assert pl.skip_url("https://example.com/unsubscribe?id=1")
    assert pl.skip_url("https://example.com/p/x/share")
    assert pl.skip_url("https://cooperpress.com/anything")
    assert pl.skip_url("https://apple.com/podcasts/show")
    assert not pl.skip_url("https://apple.com/newsroom")
    assert not pl.skip_url("https://sub.cooperpress.com/x")  # bare domains match the exact host only
    assert not pl.skip_url("https://example.com/post")


@pytest.mark.parametrize("text, skipped", [
    ("", True),
    ("   ", True),
    ("Unsubscribe", True),
    ("Click here to unsubscribe from this list", True),  # long phrase: substring match
    ("View in browser", True),
    ("Share", True),
    ("Why we shared our build cache", False),  # short phrase: exact match only
    ("React 20 is out", False),
])
def test_skip_text(sig_cfg, text, skipped):
    assert pl.skip_text(text) is skipped


def test_needs_resolve(sig_cfg):
    assert pl.needs_resolve("https://frontendfoc.us/link/123/web")
    assert pl.needs_resolve("https://someone.substack.com/redirect/abc")
    assert not pl.needs_resolve("https://someone.substack.com/p/a-post")  # already the article
    assert not pl.needs_resolve("https://example.com/link/1")


def test_sid_is_stable_and_short():
    assert pl.sid("https://example.com/a") == pl.sid("https://example.com/a")
    assert len(pl.sid("https://example.com/a")) == 12
    assert pl.sid("https://example.com/a") != pl.sid("https://example.com/b")


def test_iso_accepts_z_suffix():
    assert pl.iso("2026-12-01T12:00:00Z").utcoffset() == timedelta(0)


@pytest.mark.parametrize("url", [
    "https://react.statuscode.com/leave/AbC123xyz",
    "https://javascriptweekly.com/edit_subscription/AbC123xyz",
    "https://example.com/unsubscribe?id=1",
    "https://example.us1.list-manage.com/profile?u=1",
])
def test_subscription_links_are_skipped_whatever_the_config(sig_cfg, monkeypatch, url):
    monkeypatch.setitem(pl.SIG, "skip_url_patterns", [])
    monkeypatch.setitem(pl.SIG, "skip_domains", [])
    assert pl.skip_url(url)


@pytest.mark.parametrize("text", ["stop getting this newsletter", "Change your email address", "Unsubscribe",
                                  "Edit your subscription", "Opt out"])
def test_subscription_link_text_is_skipped_whatever_the_config(sig_cfg, monkeypatch, text):
    monkeypatch.setitem(pl.SIG, "skip_link_text", [])
    assert pl.skip_text(text)


def test_never_follow_does_not_drop_ordinary_story_links(sig_cfg):
    for u in ("https://example.com/blog/leaving-meta", "https://example.com/post/prefers-reduced-motion",
              "https://github.com/org/repo/releases/tag/v1.0"):
        assert not pl.skip_url(u)
