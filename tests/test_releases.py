"""GitHub releases watchlist (0013): version levels, pre-release filter, feed parsing, and the prune report."""
import io
import json
import os
import urllib.request
from datetime import timedelta

import pytest

import pipeline as pl
import sources as so


@pytest.mark.parametrize("tag, level", [
    ("v19.1.0", "minor"), ("v19.0.0", "major"), ("v19.1.3", "patch"), ("svelte@5.0.0", "major"),
    ("0.5.0", "major"), ("0.5.2", "patch"), ("1.84.0", "minor"), ("swift-6.0.3-RELEASE", "patch"),
    ("@biomejs/biome@2.0.0", "major"), ("b4567", None), ("", None),
])
def test_release_level(tag, level):
    assert pl.release_level(tag) == level


@pytest.mark.parametrize("tag, pre", [
    ("v15.1.0-canary.3", True), ("1.0.0rc1", True), ("v2.0.0-beta.1", True), ("v3.0.0-next.2", True),
    ("v19.1.0", False), ("swift-6.0.3-RELEASE", False), ("astro@5.1.0", False),
])
def test_prerelease(tag, pre):
    assert bool(pl.PRERELEASE.search(tag)) is pre


class _Resp(io.BytesIO):
    def __enter__(self): return self
    def __exit__(self, *a): pass


def _atom(repo, entries):
    xs = "".join(f'<entry><updated>{w}</updated><link rel="alternate" href="https://github.com/{repo}/releases/tag/{t}"/>'
                 f'<title>{t}</title><content type="html">&lt;p&gt;Notes for **{t}**&lt;/p&gt;</content></entry>' for t, w in entries)
    return f'<?xml version="1.0"?><feed xmlns="http://www.w3.org/2005/Atom">{xs}</feed>'.encode()


@pytest.fixture
def run_releases(tmp_path, monkeypatch):
    def run(repos, feeds):
        (tmp_path / "watchlist.json").write_text(json.dumps({"window_days": 4, "per_repo": 5, "repos": repos}))
        monkeypatch.setattr(pl, "ROOT", str(tmp_path))
        monkeypatch.setattr(pl, "P", lambda *a: os.path.join(str(tmp_path), *a))
        def fake(req, timeout=0):
            repo = req.full_url.split("github.com/")[1].rsplit("/releases", 1)[0]
            if repo not in feeds: raise OSError("unreachable")
            return _Resp(feeds[repo])
        monkeypatch.setattr(urllib.request, "urlopen", fake)
        pl.cmd_releases()
        return json.loads((tmp_path / "release_items.json").read_text())
    return run


def test_releases_filters(run_releases):
    fresh = (pl.NOW - timedelta(days=1)).strftime("%Y-%m-%dT%H:%M:%SZ")
    old = (pl.NOW - timedelta(days=30)).strftime("%Y-%m-%dT%H:%M:%SZ")
    items = run_releases(
        [{"repo": "facebook/react"}, {"repo": "nodejs/node", "level": "major"}, {"repo": "gone/repo"}],
        {"facebook/react": _atom("facebook/react", [("v19.2.0", fresh), ("v19.2.0-rc.1", fresh), ("v19.1.3", fresh), ("v19.1.0", old)]),
         "nodejs/node": _atom("nodejs/node", [("v25.1.0", fresh)])})
    assert [i["release"]["tag"] for i in items] == ["v19.2.0"]
    it = items[0]
    assert it["kind"] == "github" and it["publisher"] == "github" and it["tier"] == "channel"
    assert it["url"] == "https://github.com/facebook/react/releases/tag/v19.2.0" and pl.is_primary(it["url"])
    assert it["title"] == "react v19.2.0" and "Notes for" in it["snippet"] and "<p>" not in it["snippet"]


def test_releases_tag_filter_before_cap(run_releases):
    """Monorepo package releases must not push the main package out of the per-repo cap."""
    fresh = (pl.NOW - timedelta(days=1)).strftime("%Y-%m-%dT%H:%M:%SZ")
    entries = [(f"@astrojs/pkg{i}@1.{i}.0", fresh) for i in range(8)] + [("astro@5.1.0", fresh)]
    items = run_releases([{"repo": "withastro/astro", "tag": "^astro@"}], {"withastro/astro": _atom("withastro/astro", entries)})
    assert [i["release"]["tag"] for i in items] == ["astro@5.1.0"]


def test_release_is_not_a_publisher():
    s = {"publishers": {"github"}, "hn": {"points": 0}, "lobsters": {"score": 0}, "primary": True}
    assert pl.pre_score(s) == 1.0


def test_status_prune(monkeypatch, capsys):
    rows = [
        {"source_id": "a", "kind": "rss", "title": "Blog", "feed_url": "https://a.com/feed", "origin_key": "a.com", "status": "active", "last_entry_at": "2026-12-01"},
        {"source_id": "b", "kind": "rss", "title": "Blog", "feed_url": "https://b.com/feed", "origin_key": "b.com", "status": "active", "last_entry_at": "2026-11-01"},
        {"source_id": "c", "kind": "rss", "title": "Kent C. Dodds", "feed_url": "u1", "origin_key": "kentcdodds.com", "status": "active", "last_entry_at": "2026-12-01"},
        {"source_id": "d", "kind": "rss", "title": "Kent C Dodds", "feed_url": "u2", "origin_key": "kentcdodds.com", "status": "slow", "last_entry_at": "2026-08-01"},
        {"source_id": "e", "kind": "rss", "title": "Old", "feed_url": "u3", "origin_key": "old.com", "status": "dead", "last_entry_at": None},
        {"source_id": "f", "kind": "rss", "title": "Gone", "feed_url": "u4", "origin_key": "gone.com", "status": "unsubscribed"},
    ]
    monkeypatch.setattr(so, "_cs", lambda: None)
    monkeypatch.setattr(so, "load_sources", lambda cs: rows)
    so.cmd_status("prune")
    lines = [l.split("\t") for l in capsys.readouterr().out.splitlines() if "\t" in l]
    assert {l[0].strip(): l[4] for l in lines} == {"d": "duplicate of rss u1", "e": "dead: last entry never"}
