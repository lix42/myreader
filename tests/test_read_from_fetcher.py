"""Reading the digest's entries from our own fetcher, and the dry run beside Feedbin (0023)."""
from datetime import timedelta

import pytest

import pipeline as pl
import selffetch

NL = "https://newsletters.feedbinusercontent.com/1/x.html"


def _fb(i, title="A post", url=None, created="2026-12-20T00:00:00Z"):
    return {"id": i, "feed_id": i, "url": url or f"https://fb.example/{i}", "title": title, "created_at": created}


def _mine(i, title="A post", feed="Blog", self_only=False, newsletter=False, created="2026-12-20T00:00:00Z"):
    url = pl.SELF_NEWSLETTER + i if newsletter else f"https://mine.example/{i}"
    return {"id": i, "feed_id": "s_" + i, "url": url, "title": title, "feed": feed, "self_only": self_only, "created_at": created}


def _ids(pairs):
    return [e["id"] for e, _ in pairs]


FEEDBIN = [(_fb(1), "Blog"), (_fb(2, "Issue 1", NL), "React Status"), (_fb(3, "Issue 9", NL), "TLDR")]
MINE = [_mine("a"), _mine("b", feed="Only ours", self_only=True), _mine("c", "Issue 1", "React Status", newsletter=True)]


@pytest.mark.parametrize("read_from,want", [
    ({}, [1, 2, 3, "b"]),  # Feedbin is the default; a source only we follow is read anyway
    ({"rss": "feedbin", "newsletter": "feedbin"}, [1, 2, 3, "b"]),
    ({"rss": "self"}, [2, 3, "a", "b"]),
    ({"newsletter": "self"}, [1, 3, "b", "c"]),  # Feedbin still supplies the sender that hasn't moved
    ({"rss": "self", "newsletter": "self"}, [3, "a", "b", "c"]),
])
def test_select_entries(read_from, want):
    pairs = pl.select_entries(FEEDBIN, MINE, read_from)
    assert _ids(pairs) == want
    assert dict((e["id"], f) for e, f in pairs)["b"] == "Only ours"


@pytest.mark.parametrize("hours,fresh", [(1, True), (pl.SELF_MAX_AGE_H + 1, False)])
def test_self_entries_ignores_an_earlier_runs_pull(tmp_path, monkeypatch, hours, fresh):
    monkeypatch.setattr(pl, "P", lambda *a: str(tmp_path.joinpath(*a)))
    assert pl.self_entries() is None
    pl.jsave(pl.P(pl.SELF_ENTRIES), {"pulled_at": (pl.NOW - timedelta(hours=hours)).isoformat(), "entries": [_mine("a")]})
    assert (pl.self_entries() is not None) is fresh


def test_registry_knows_the_tier_by_either_id(tmp_path, monkeypatch):
    monkeypatch.setattr(pl, "P", lambda *a: str(tmp_path.joinpath(*a)))
    monkeypatch.setattr(pl, "_REG", None)
    pl.jsave(pl.P("sources.json"), {"sources": [
        {"source_id": "s_a", "feedbin_feed_id": 7, "tier": "t1_frontend", "status": "active"},
        {"source_id": "s_b", "feedbin_feed_id": None, "tier": "t2_eng_ai", "status": "active"},
        {"source_id": "s_c", "feedbin_feed_id": 9, "tier": "t1_frontend", "status": "unsubscribed"}]})
    assert pl.registry()["tiers"] == {7: "t1_frontend", "s_a": "t1_frontend", "s_b": "t2_eng_ai"}


def _row(i, kind="rss", **kw):
    return {"item_id": i, "source_id": "s_" + i, "kind": kind, "url": "https://x.example/" + i, "title": "T " + i, "author": None,
            "snippet": "A snippet", "published": "2026-12-20T00:00:00Z", "first_seen_at": "2026-12-20T01:00:00Z",
            "feed": "Feed " + i, "channel": "feedbin", **kw}


def test_to_entries(registry):
    rows = [_row("a"), _row("b", channel="self"), _row("n", "newsletter", channel="self"),
            _row("confirm", "newsletter", channel="self"), _row("gone", "newsletter", channel="self"),
            _row("new", "newsletter", feed=None, author="New Sender")]
    out, missing = selffetch.to_entries(rows, {"n": "<p>issue</p>", "gone": None, "confirm": "<p>c</p>", "new": "<p>x</p>"}, {"confirm"})
    assert [e["id"] for e in out] == ["a", "b", "n", "new"]  # a confirmation's links are never queued
    assert missing == ["T gone"]
    assert [e["self_only"] for e in out] == [False, True, False, False]  # moved newsletters also reach Feedbin
    assert out[3]["feed"] == "New Sender"
    items, pending = pl.entry_items(out[0], out[0]["feed"])
    assert (items[0]["kind"], items[0]["title"], items[0]["snippet"], pending) == ("post", "T a", "A snippet", [])


def test_missing_issues_counts_only_senders_that_moved():
    mine = [_mine("c", "Issue 2", "React Status", newsletter=True, created="2026-12-20T00:00:00Z")]
    feedbin = [(_fb(1, "Issue 1", NL, "2026-12-13T00:00:00Z"), "React Status"),  # before the sender moved
               (_fb(2, "Issue 2", NL, "2026-12-20T00:00:05Z"), "React Status"),
               (_fb(3, "Issue 3", NL, "2026-12-27T00:00:00Z"), "React Status"),
               (_fb(4, "Issue 3", NL, "2026-12-27T00:01:00Z"), "React Status"),  # the old sign-up's second copy
               (_fb(5, "Daily", NL, "2026-12-27T00:00:00Z"), "TLDR")]
    assert selffetch.missing_issues(feedbin, mine) == ["React Status: Issue 3"]


def _story(i):
    return {"id": i, "titles": ["Story " + i], "url": "https://s.example/" + i}


def test_dry_diff():
    cards = [{"id": i, "title": i, "url": i, "ids": ids} for i, ids in (("a", ["a"]), ("b", ["b", "b2"]), ("c", ["c"]), ("d", ["d"]))]
    out = selffetch.dry_diff(cards, {"a", "b", "b2", "c", "d"}, [_story(i) for i in ("a", "b2", "c", "x")], [_story(i) for i in ("a", "b2", "x")])
    assert (out["cards"], out["kept"]) == (4, 2)  # b is kept through the story merged into it
    assert [(c["id"], c["why"]) for c in out["lost"]] == [("c", "ranked too low"), ("d", selffetch.NOT_FETCHED)]
    assert [n["id"] for n in out["new"]] == ["x"]


def test_note_arrivals_marks_late_stories_once():
    def lost(i, why=selffetch.NOT_FETCHED): return {"id": i, "why": why}
    hist = {"2026-12-28": {"lost": [dict(lost("a"), arrived="2026-12-29"), lost("b"), lost("c"), lost("r", "ranked too low")]},
            "2026-12-30": {"lost": [lost("b")]}}
    out = selffetch.note_arrivals(hist, {"a", "b", "r"}, "2026-12-30")
    assert [c.get("arrived") for c in out["2026-12-28"]["lost"]] == ["2026-12-29", "2026-12-30", None, None]
    assert "arrived" not in out["2026-12-30"]["lost"][0]
