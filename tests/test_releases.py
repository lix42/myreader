"""GitHub releases watchlist (0013, 0022): version levels, pre-release filter, the fetcher's rows, and the prune report."""
import json
import os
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


def _rows(repo, entries):
    """fetched_items rows as the fetcher stores a repo's releases.atom (0022)."""
    return [{"source_id": pl.RELEASE_SOURCE + repo, "url": f"https://github.com/{repo}/releases/tag/{t}", "title": t,
             "snippet": f"Notes for **{t}**", "published": w} for t, w in entries]


def _ts(d):
    return (pl.NOW - timedelta(days=d)).strftime("%Y-%m-%dT%H:%M:%SZ")


@pytest.fixture
def run_releases(tmp_path, monkeypatch):
    def run(repos, rows, states=None):
        (tmp_path / "watchlist.json").write_text(json.dumps({"window_days": 4, "per_repo": 5, "repos": repos}))
        monkeypatch.setattr(pl, "ROOT", str(tmp_path))
        monkeypatch.setattr(pl, "P", lambda *a: os.path.join(str(tmp_path), *a))
        if states is None:
            states = [{"source_id": pl.RELEASE_SOURCE + r["repo"], "last_ok_at": _ts(0.1), "last_http": 200} for r in repos]

        class CS:
            @staticmethod
            def query(sql, params=None):
                if "FROM fetch_state" in sql: return states
                since = params[0]
                return [x for x in rows if x["published"] >= since]
        monkeypatch.setattr(pl, "_cs", lambda: CS)
        pl.cmd_releases()
        return json.loads((tmp_path / "release_items.json").read_text())
    return run


def test_releases_filters(run_releases):
    fresh, old = _ts(1), _ts(30)
    items = run_releases(
        [{"repo": "facebook/react"}, {"repo": "nodejs/node", "level": "major"}, {"repo": "gone/repo"}],
        _rows("facebook/react", [("v19.2.0", fresh), ("v19.2.0-rc.1", fresh), ("v19.1.3", fresh), ("v19.1.0", old)])
        + _rows("nodejs/node", [("v25.1.0", fresh)]))
    assert [i["release"]["tag"] for i in items] == ["v19.2.0"]
    it = items[0]
    assert it["kind"] == "github" and it["publisher"] == "github" and it["tier"] == "channel"
    assert it["url"] == "https://github.com/facebook/react/releases/tag/v19.2.0" and pl.is_primary(it["url"])
    assert it["title"] == "react v19.2.0" and "Notes for" in it["snippet"] and "**" not in it["snippet"]


def test_releases_tag_filter_before_cap(run_releases):
    """Monorepo package releases must not push the main package out of the per-repo cap."""
    entries = [(f"@astrojs/pkg{i}@1.{i}.0", _ts(1 + i / 100)) for i in range(8)] + [("astro@5.1.0", _ts(2))]
    items = run_releases([{"repo": "withastro/astro", "tag": "^astro@"}], _rows("withastro/astro", entries))
    assert [i["release"]["tag"] for i in items] == ["astro@5.1.0"]


def test_releases_newest_first_within_cap():
    rows = _rows("o/r", [(f"v1.{i}.0", _ts(3 - i / 10)) for i in range(7)])  # v1.6.0 newest
    out, _ = pl.release_items({"per_repo": 2, "repos": [{"repo": "o/r"}]}, rows, pl.NOW - timedelta(days=4))
    assert [i["release"]["tag"] for i in out] == ["v1.6.0", "v1.5.0"]


def test_release_health():
    wl = {"repos": [{"repo": "a/ok"}, {"repo": "b/stale"}, {"repo": "c/new"}, {"repo": "d/never"}]}
    states = [{"source_id": "gh:a/ok", "last_ok_at": _ts(0.5), "last_http": 304},
              {"source_id": "gh:b/stale", "last_ok_at": _ts(3), "last_http": 403, "last_error": "HTTP 403"},
              {"source_id": "gh:d/never", "last_ok_at": None, "last_http": 0, "last_error": "timeout"}]
    assert pl.release_health(wl, states, pl.NOW) == [
        "b/stale (HTTP 403: HTTP 403)", "c/new (not fetched yet)", "d/never (HTTP 0: timeout)"]


def test_releases_reports_unread_repos(run_releases, capsys):
    run_releases([{"repo": "a/b"}], [], states=[])
    assert "not read by the fetcher in the last day 1: a/b (not fetched yet)" in capsys.readouterr().out


def test_release_is_not_a_publisher():
    s: pl.Story = {"publishers": {"github"}, "hn": {"points": 0}, "lobsters": {"score": 0}, "primary": True}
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
