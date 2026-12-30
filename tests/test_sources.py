from datetime import timedelta
from typing import Any

import pytest

import sources as so


def test_to_dt_formats():
    assert so.to_dt("2026-12-01T12:00:00Z").isoformat() == "2026-12-01T12:00:00+00:00"
    assert so.to_dt("2026-12-01T12:00:00").tzinfo is not None  # naive -> UTC
    assert so.to_dt("Tue, 01 Dec 2026 12:00:00 GMT").isoformat() == "2026-12-01T12:00:00+00:00"
    assert so.to_dt("") is None and so.to_dt(None) is None and so.to_dt("not a date") is None


def test_days_ago(now):
    assert so.days_ago((now - timedelta(days=2)).isoformat()) == pytest.approx(2)
    assert so.days_ago(None) is None
    assert so.age_or_never(None) == float("inf")


@pytest.mark.parametrize("url, want", [
    ("https://www.example.com/feed/", "example.com/feed"),
    ("http://Example.com/feed", "example.com/feed"),
    ("https://example.com/", "example.com"),
    ("http://substack.com?" + "a" * 40, "substack.com?" + "a" * 40),
    ("", ""),
    (None, ""),
])
def test_norm_feed(url, want):
    assert so.norm_feed(url) == want


def test_new_id_avoids_taken_ids():
    a = so.new_id("seed", set())
    assert a.startswith("s_") and len(a) == 12
    assert so.new_id("seed", set()) == a
    assert so.new_id("seed", {a}) not in {a}


def test_activity(now):
    dates = [(now - timedelta(days=d)).isoformat() for d in (1, 3, 5, 200, 400)] + [None, "garbage",
             (now + timedelta(days=5)).isoformat()]  # future-dated entries are ignored
    last, cadence, n90 = so.activity(dates)
    assert last == (now - timedelta(days=1)).isoformat(timespec="seconds")
    assert cadence == 2.0  # median gap within the last year: [2, 2, 195]
    assert n90 == 3
    assert so.activity([]) == (None, None, 0)


def test_activity_counts_an_issue_once(now):
    # two addresses get every weekly issue, minutes apart, once across midnight UTC
    dates = [(now - timedelta(days=d, minutes=m)).isoformat() for d in (1, 8, 15, 22) for m in (0, 8, 51)]
    assert so.activity(dates, "newsletter") == ((now - timedelta(days=1)).isoformat(timespec="seconds"), 7.0, 4)
    daily = [(now - timedelta(days=d)).isoformat() for d in (1, 2, 3, 4)]
    assert so.activity(daily, "newsletter")[1:] == (1.0, 4)
    # an RSS feed that posts several times a day keeps its short cadence; one batch timestamp is no cadence
    assert so.activity([(now - timedelta(hours=h)).isoformat() for h in (1, 4, 7)])[1] == 0.12
    assert so.activity([now.isoformat()] * 5)[1:] == (None, 5)


def _nl(i, title, status, added, **kw):
    return dict({"source_id": i, "kind": "newsletter", "title": title, "status": status, "added_at": added}, **kw)


def test_mark_merged_keeps_one_live_row_per_newsletter(src_cfg):
    rows = [_nl("pulse", "The Pragmatic Engineer", "active", "2024"), _nl("podcast", "The Pragmatic Engineer", "active", "2023"),
            _nl("old", "The Pragmatic Engineer", "dead", "2022"), _nl("wait", "The Pragmatic Engineer", "pending", "2021"),
            _nl("epic", "Kent C. Dodds", "slow", "2020"), _nl("kcd", "Kent C. Dodds", "active", "2025"),
            _nl("s1", "Substack", "active", "2023"), _nl("s2", "Substack", "active", "2024"),
            _nl("feed", "Kent C. Dodds", "active", "2019", kind="rss")]
    so.mark_merged(rows)
    assert {r["source_id"]: r["status"] for r in rows} == {
        "podcast": "active", "pulse": "merged", "old": "dead", "wait": "pending", "kcd": "active", "epic": "merged",
        "s1": "active", "s2": "active", "feed": "active"}


def test_merged_row_takes_over_when_the_kept_one_goes(now, src_cfg):
    recent = (now - timedelta(days=3)).isoformat()
    rows = [_nl("a", "Letter", "unsubscribed", "2023", last_entry_at=recent), _nl("b", "Letter", "merged", "2024", last_entry_at=recent)]
    for r in rows: r["status"] = so.status_of(r["last_entry_at"], r["status"])
    so.mark_merged(rows)
    assert [r["status"] for r in rows] == ["unsubscribed", "active"]


def test_merged_origin_counts_as_followed(monkeypatch):
    import pipeline as pl
    monkeypatch.setattr(pl, "_REG", {"tiers": {}, "origins": {"epicweb.dev": ["merged"]}})
    assert (pl.origin_info("https://epicweb.dev/post", {}) or {}).get("status") == "followed"


@pytest.mark.parametrize("age, current, want", [
    (10, None, "active"), (100, "active", "slow"), (400, None, "dormant"), (1000, None, "dead"),
    (10, "pending", "pending"), (10, "unsubscribed", "unsubscribed"),
    (None, "dead", "dead"), (None, "active", "unchecked"),
])
def test_status_of(now, src_cfg, age, current, want):
    last = None if age is None else (now - timedelta(days=age)).isoformat()
    assert so.status_of(last, current) == want


RSS = b"""<?xml version="1.0"?>
<rss version="2.0" xmlns:atom="http://www.w3.org/2005/Atom"><channel>
  <title>Blog</title><atom:link href="https://b.example/feed" rel="self"/><link>https://b.example/</link>
  <item><title>One</title><link>https://b.example/1</link><pubDate>Tue, 01 Dec 2026 12:00:00 GMT</pubDate></item>
  <item><title>Two</title><link>https://b.example/2</link></item>
</channel></rss>"""

RDF = b"""<?xml version="1.0"?>
<rdf:RDF xmlns:rdf="http://www.w3.org/1999/02/22-rdf-syntax-ns#" xmlns="http://purl.org/rss/1.0/" xmlns:dc="http://purl.org/dc/elements/1.1/">
  <channel><title>RDF Blog</title><link>https://r.example/</link></channel>
  <item><title>A</title><link>https://r.example/a</link><dc:date>2026-12-01T00:00:00Z</dc:date></item>
</rdf:RDF>"""

ATOM = b"""<?xml version="1.0" encoding="utf-8"?>
<feed xmlns="http://www.w3.org/2005/Atom">
  <title>Atom Blog</title><link rel="self" href="https://a.example/atom.xml"/><link href="https://a.example/"/>
  <entry><title>E1</title><link rel="alternate" href="https://a.example/e1"/><updated>2026-11-30T00:00:00Z</updated></entry>
</feed>"""

JSONFEED = b"""{"version": "https://jsonfeed.org/version/1.1", "title": "JSON Blog", "home_page_url": "https://j.example/",
  "items": [{"title": "J1", "url": "https://j.example/1", "date_published": "2026-12-01T00:00:00Z"}]}"""


def test_parse_feed_rss():
    f = so.parse_feed(RSS)
    assert f and (f["format"], f["title"], f["site_url"]) == ("rss", "Blog", "https://b.example/")  # skips empty atom:link
    assert f["items"] == [{"title": "One", "url": "https://b.example/1", "published": "Tue, 01 Dec 2026 12:00:00 GMT"},
                          {"title": "Two", "url": "https://b.example/2", "published": None}]


def test_parse_feed_rdf():
    f = so.parse_feed(RDF)
    assert f and f["format"] == "rss" and f["title"] == "RDF Blog"
    assert f["items"] == [{"title": "A", "url": "https://r.example/a", "published": "2026-12-01T00:00:00Z"}]


def test_parse_feed_atom():
    f = so.parse_feed(ATOM)
    assert f and (f["format"], f["title"], f["site_url"]) == ("atom", "Atom Blog", "https://a.example/")
    assert f["items"] == [{"title": "E1", "url": "https://a.example/e1", "published": "2026-11-30T00:00:00Z"}]


def test_parse_feed_json():
    f = so.parse_feed(JSONFEED)
    assert f and (f["format"], f["title"], f["site_url"]) == ("json", "JSON Blog", "https://j.example/")
    assert f["items"][0]["url"] == "https://j.example/1"


@pytest.mark.parametrize("body", [b"", b"<html><body>hi</body></html>", b"<rss><broken", b'{"title": "not a feed"}',
                                  b"{broken", b"plain text"])
def test_parse_feed_rejects_non_feeds(body):
    assert so.parse_feed(body) is None


@pytest.mark.parametrize("url, want", [
    ("https://github.com/vitejs/vite/pull/1", "https://github.com/vitejs/vite/releases.atom"),
    ("https://medium.com/@someone/post", "https://medium.com/feed/@someone"),
    ("https://dev.to/someone/post", "https://dev.to/feed/someone"),
    ("https://someone.substack.com/p/x", "https://someone.substack.com/feed"),
    ("https://example.com/post", None),
])
def test_platform_feed(src_cfg, url, want):
    assert so.platform_feed(url) == want


def test_tracked_matches(src_cfg):
    rows: list[so.Source] = [
        {"source_id": "s_1", "title": "Blog", "kind": "rss", "status": "active", "feed_url": "https://www.b.example/feed/",
         "origin_key": "b.example"},
        {"source_id": "s_2", "title": "Other", "kind": "rss", "status": "active", "feed_url": "https://o.example/rss",
         "origin_key": "o.example"},
    ]
    subs = [{"title": "New", "feed_url": "https://n.example/feed"}]
    by_feed = so.tracked_matches("http://b.example/feed", rows, subs)
    assert [(m["source_id"], m["match"]) for m in by_feed] == [("s_1", "feed")]
    by_origin = so.tracked_matches("https://o.example/2026/a-post", rows, subs)
    assert [(m["source_id"], m["match"]) for m in by_origin] == [("s_2", "origin")]
    only_feedbin = so.tracked_matches("https://n.example/feed/", rows, subs)
    assert only_feedbin == [{"title": "New", "feed_url": "https://n.example/feed",
                             "match": "feedbin (not yet in the registry: run sync)"}]


def test_describe_sub(src_cfg):
    rss = so.describe_sub({"id": 1, "feed_id": 2, "title": "Blog", "feed_url": "https://feeds.feedburner.com/blog",
                           "site_url": "https://www.blog.example/"})
    assert (rss["kind"], rss["origin_key"], rss["feedbin_feed_id"]) == ("rss", "blog.example", 2)
    nl = so.describe_sub({"id": 3, "feed_id": 4, "title": "Letter", "feed_url": "http://substack.com?" + "0" * 40,
                          "site_url": "https://substack.com"})
    assert (nl["kind"], nl["origin_key"]) == ("newsletter", None)  # a shared mail host names no author


def test_merge_self_newsletters_registers_and_refreshes():
    import hashlib, json
    sender = "javascriptweekly.cooperpress.com"
    sid = "s_" + hashlib.sha1(("mailto:" + sender).encode()).hexdigest()[:10]  # the Worker's newsletterSourceId
    st = {"source_id": sid, "last_entry_at": "2026-12-03T16:30:00Z",
          "meta": json.dumps({"sender": sender, "name": "JavaScript Weekly", "from": "jsw@peterc.org"})}
    rows: dict[str, so.Source] = {}
    assert so.merge_self_newsletters(rows, [st, {"source_id": "s_x", "meta": None}]) == ["JavaScript Weekly"]
    r = rows[sid]
    assert r["kind"] == "newsletter" and r["channel"] == "self" and r["added_via"] == "self"
    assert r["feed_url"] == "mailto:" + sender and r["last_entry_at"] == "2026-12-03T16:30:00Z"
    assert r["status"] == "unchecked"  # sync's status pass sets it from last_entry_at
    # a later issue only moves last_entry_at forward, and Li's title edits stay
    r["title"] = "JSW"
    st2 = dict(st, last_entry_at="2026-12-10T16:30:00Z")
    assert so.merge_self_newsletters(rows, [st2]) == []
    assert rows[sid]["title"] == "JSW" and rows[sid]["last_entry_at"] == "2026-12-10T16:30:00Z"
    assert so.merge_self_newsletters(rows, [st]) == [] and rows[sid]["last_entry_at"] == "2026-12-10T16:30:00Z"


def _pending(sid, title, origin, tier="t1_frontend"):
    return {"source_id": sid, "kind": "newsletter", "channel": "feedbin", "status": "pending", "title": title, "feed_url": None,
            "site_url": f"https://{origin}/", "origin_key": origin, "publisher": title, "tier": tier, "added_via": "li", "note": "Li asked"}


def _mail(sid, name, sender):
    import json
    return {"source_id": sid, "last_entry_at": "2026-12-10T16:30:00Z",
            "meta": json.dumps({"sender": sender, "from": sender, "name": name})}


def test_email_sender_takes_over_the_pending_row(src_cfg):
    rows = {"s_p": _pending("s_p", "This Week in React", "thisweekinreact.com", "t2_eng_ai")}
    st = _mail("s_mail", "Sébastien Lorber", "sebastien@thisweekinreact.com")  # only the domain matches
    assert so.merge_self_newsletters(rows, [st]) == ["This Week in React"]
    assert [i for i, r in rows.items() if r["status"] not in ("pending", "unsubscribed")] == ["s_mail"]
    new, old = rows["s_mail"], rows["s_p"]
    assert (new["title"], new["origin_key"], new["added_via"]) == ("This Week in React", "thisweekinreact.com", "li")
    assert new["channel"] == "self" and new["tier"] and "Li asked" in new["note"]
    assert old["status"] == "unsubscribed" and old["removed_at"] and "s_mail" in old["note"]
    # sync runs before confirm: the closed request still lets the run click this sender's confirmation, and only this one's
    import json
    assert so.confirm_source("s_mail", json.loads(st["meta"]), rows.values()) is old
    other = {"name": "Other", "from": "x@other.example"}
    assert so.confirm_source("s_other", other, rows.values()) is None
    # the next sync changes nothing
    snapshot = json.dumps(rows, sort_keys=True)
    assert so.merge_self_newsletters(rows, [st]) == [] and json.dumps(rows, sort_keys=True) == snapshot


def test_pending_take_over_prefers_the_name_and_ignores_strangers(src_cfg):
    rows = {"s_a": _pending("s_a", "Alpha Letter", "news.example"), "s_b": _pending("s_b", "Beta Letter", "news.example")}
    so.merge_self_newsletters(rows, [_mail("s_x", "Stranger", "x@other.example")])
    assert rows["s_a"]["status"] == rows["s_b"]["status"] == "pending"
    so.merge_self_newsletters(rows, [_mail("s_mb", "Beta Letter", "beta@news.example")])
    assert (rows["s_a"]["status"], rows["s_b"]["status"]) == ("pending", "unsubscribed")
    assert rows["s_mb"]["title"] == "Beta Letter"


FEEDBIN_ROWS: list[so.Source] = [
    {"kind": "newsletter", "channel": "feedbin", "status": "active", "title": "Node Weekly",
     "feed_url": "http://cooperpress.com?" + "a" * 40, "origin_key": None},
    {"kind": "newsletter", "channel": "feedbin", "status": "merged", "title": "Bytes",
     "feed_url": "http://ui.dev?" + "b" * 40, "origin_key": "bytes.dev"},
    {"kind": "newsletter", "channel": "feedbin", "status": "unsubscribed", "title": "Old Letter",
     "feed_url": "http://old.example?" + "c" * 40, "origin_key": None},
    {"kind": "newsletter", "channel": "self", "status": "unchecked", "title": "Spam Weekly", "feed_url": "mailto:x@spam.example"},
    {"kind": "newsletter", "channel": "li", "status": "pending", "title": "The Pragmatic Engineer",
     "feed_url": None, "origin_key": "newsletter.pragmaticengineer.com"},
]


@pytest.mark.parametrize("meta, want", [
    ({"name": "Node Weekly", "from": "node@cooperpress.com"}, "Node Weekly"),  # name
    ({"name": "Cooperpress", "from": "frontend@cooperpress.com"}, "Node Weekly"),  # sender domain
    ({"name": "The Pragmatic Engineer", "from": "pragmaticengineer@substack.com"}, "The Pragmatic Engineer"),  # pending
    ({"name": "Someone", "from": "x@substack.com", "list_id": "newsletter.pragmaticengineer.com"}, "The Pragmatic Engineer"),
    ({"name": "Random Substack", "from": "random@substack.com"}, None),  # shared host alone never matches
    ({"name": "Spam Weekly", "from": "x@spam.example"}, None),  # only its own self row: not followed
    ({"name": "Old Letter", "from": "a@old.example"}, None),  # unsubscribed
    ({"name": "Tyler", "from": "tyler@ui.dev"}, "Bytes"),  # merged rows are followed (0025)
])
def test_confirm_match(src_cfg, meta, want):
    r = so.confirm_match(meta, FEEDBIN_ROWS)
    assert (r and r["title"]) == want


def test_confirm_link_picks_the_confirm_link_only():
    body = ('<a href="https://nodeweekly.com/unsubscribe/x">Unsubscribe</a>'
            '<a href="https://nodeweekly.com/prefs">Confirm your preferences</a>'
            '<a href="http://insecure.example/confirm">Confirm</a>'
            '<a href="https://nodeweekly.com/letmein/abc&amp;x=1">Click here to <b>confirm</b> your subscription</a>')
    assert so.confirm_link(body) == "https://nodeweekly.com/letmein/abc&x=1"
    assert so.confirm_link('<pre><a href="https://substack.com/confirm?token=t">https://substack.com/confirm?token=t</a></pre>') \
        == "https://substack.com/confirm?token=t"
    assert so.confirm_link('<a href="https://x.example/read">Read the issue</a>') is None
    # Cooperpress footers: never the leave or edit-subscription link, even when its wording looks like a confirm
    assert so.confirm_link('<a href="https://nodeweekly.com/leave/abc">Confirm: stop getting this newsletter</a>'
                           '<a href="https://nodeweekly.com/edit_subscription/abc">Verify and change your email</a>') is None


def test_confirmed_page():
    assert so.confirmed_page("<h1>You're subscribed!</h1>")
    assert so.confirmed_page("<p>Subscription confirmed</p>")
    assert not so.confirmed_page('<form method="post"><button>Confirm subscription</button></form>')
    assert not so.confirmed_page("<p>Something went wrong</p>")


def test_first_issues_skips_confirmations_and_checked_senders():
    rows: dict[str, so.Source] = {"s_a": {"source_id": "s_a", "title": "A", "note": None},
            "s_b": {"source_id": "s_b", "title": "B", "note": "parse-checked 2026-12-10: ok"}}
    items = [
        {"source_id": "s_a", "item_id": "i_1", "title": "Confirm your newsletter subscriptions"},
        {"source_id": "s_a", "item_id": "i_2", "title": "A #1: first issue"},
        {"source_id": "s_a", "item_id": "i_3", "title": "A #2"},
        {"source_id": "s_b", "item_id": "i_4", "title": "B #9"},
        {"source_id": "s_unknown", "item_id": "i_5", "title": "not registered yet"},
    ]
    assert [(r["source_id"], it["item_id"]) for r, it in so.first_issues(rows, items)] == [("s_a", "i_2")]


# ---------- Follow clicks on the page (0024) ----------
FEED = "https://zed.dev/blog.rss"


def _sugg(**kw):
    return {"zed.dev": dict({"origin_key": "zed.dev", "kind": "rss", "status": "proposed", "feed_url": FEED, "site_url": "https://zed.dev/blog",
                             "title": "Zed", "story_ids": ["a"], "checked_at": "2026-11-20T00:00:00+00:00"}, **kw)}


def _click(at="2026-11-30T10:00:00.000Z", **kw):
    return [{"id": "zed_2edev", "data": dict({"origin_key": "zed.dev", "follow": True, "updatedAt": at}, **kw)}]


def _valid(url):
    return {"ok": True, "feed_url": url, "title": "Zed Blog", "site_url": "https://zed.dev/blog", "cadence_days": 4.0,
            "entries_90d": 9, "last_item_at": "2026-11-29T00:00:00+00:00"}


def _never(url):
    raise AssertionError("must not fetch " + url)


def test_follow_click_registers_a_self_feed_once(now, src_cfg):
    rows: dict[str, Any] = {}
    sugg = _sugg()
    res, new, changed = so.apply_follows(_click(feed_url="https://evil.example/feed"), rows, sugg, {"a": {"features": {"area": "frontend"}}}, _valid)
    r = new[0]
    assert (r["kind"], r["channel"], r["feed_url"], r["tier"], r["status"]) == ("rss", "self", FEED, "t1_frontend", "active")
    assert all(r.get(c) for c in ("title", "publisher", "origin_key", "added_at", "added_via"))
    assert rows[r["source_id"]] is r and changed[0]["status"] == "accepted" and res[0]["status"] == "followed"
    # the doc stays on the page: the next run changes nothing
    res, new, changed = so.apply_follows(_click(), rows, sugg, {}, _never)
    assert res[0]["status"] == "followed" and not new and not changed


def test_follow_undone_or_without_a_feed(now, src_cfg):
    assert so.apply_follows(_click(follow=False), {}, _sugg(), {}, _never) == ([], [], [])
    res, new, _ = so.apply_follows(_click(), {}, _sugg(feed_url=None), {}, _never)
    assert res[0]["status"] == "failed" and not new


def test_follow_dropped_source_stays_dropped_until_a_newer_click(now, src_cfg):
    rows: dict[str, Any] = {"s_1": {"source_id": "s_1", "kind": "rss", "channel": "self", "title": "Zed", "feed_url": FEED, "status": "unsubscribed",
                    "added_at": "2026-11-01", "added_via": "suggestion", "removed_at": "2026-11-28"}}
    sugg = _sugg(status="accepted", checked_at="2026-11-30T12:00:00+00:00")
    res, new, _ = so.apply_follows(_click(), rows, sugg, {}, _never)
    assert res[0]["status"] == "dropped" and not new
    res, new, _ = so.apply_follows(_click("2026-12-01T09:00:00.000Z"), rows, sugg, {}, _valid)
    assert res[0]["status"] == "followed" and len(rows) == 1  # the old row is reused
    assert new[0]["source_id"] == "s_1" and new[0]["status"] == "active" and new[0]["removed_at"] is None


def test_follow_links_an_already_followed_feed_and_survives_an_unreadable_one(now, src_cfg):
    rows: dict[str, Any] = {"s_1": {"source_id": "s_1", "kind": "rss", "channel": "feedbin", "title": "Zed", "feed_url": FEED + "/", "status": "active"}}
    res, new, changed = so.apply_follows(_click(), rows, _sugg(), {}, _never)
    assert res[0]["status"] == "followed" and not new and changed[0]["status"] == "accepted"
    rows["s_1"].update(feed_url="https://zed.dev/moved.rss", feedbin_feed_id=7)  # the suggestion redirects to a followed feed
    _, new, _ = so.apply_follows(_click(), rows, _sugg(), {}, lambda u: _valid("https://zed.dev/moved.rss"))
    assert not new and rows["s_1"]["channel"] == "feedbin" and rows["s_1"]["feedbin_feed_id"] == 7
    _, new, _ = so.apply_follows(_click(), {}, _sugg(), {}, lambda u: {"ok": False, "feed_url": u, "error": "HTTPError: 403"})
    assert new[0]["status"] == "unchecked" and new[0]["feed_url"] == FEED and new[0]["tier"] == "t2_eng_ai" and "403" in (new[0]["note"] or "")


def test_refresh_self_feeds(now):
    rows: dict[str, Any] = {"s": {"source_id": "s", "kind": "rss", "channel": "self", "last_entry_at": "2026-10-01T00:00:00+00:00", "cadence_days": 30.0},
            "f": {"source_id": "f", "kind": "rss", "channel": "feedbin", "last_entry_at": None}}
    states = [{"source_id": i, "last_entry_at": "2026-11-28T00:00:00Z"} for i in ("s", "f")]
    so.refresh_self_feeds(rows, states, [])
    assert rows["s"]["last_entry_at"].startswith("2026-11-28") and rows["s"]["cadence_days"] == 30.0  # too few items: kept
    assert rows["f"]["last_entry_at"] is None
    so.refresh_self_feeds(rows, states, [{"source_id": "s", "published": f"2026-11-{d}T00:00:00Z"} for d in (24, 26, 28)])
    assert rows["s"]["cadence_days"] == 2.0


def test_follow_undone_after_the_run_applied_it(now, src_cfg):
    rows: dict[str, Any] = {}
    sugg = _sugg()
    so.apply_follows(_click(), rows, sugg, {}, _valid)
    sugg["zed.dev"]["checked_at"] = "2026-11-30T12:00:00+00:00"
    _, new, _ = so.apply_follows(_click(follow=False), rows, sugg, {}, _never)  # older than the decision
    assert not new
    res, new, changed = so.apply_follows(_click("2026-11-30T13:00:00Z", follow=False), rows, sugg, {}, _never)
    assert not res and new[0]["status"] == "unsubscribed" and changed[0]["status"] == "proposed"
    # a feed that Feedbin has is never touched
    rows["s_1"] = {"source_id": "s_1", "kind": "rss", "channel": "feedbin", "title": "Zed", "feed_url": FEED, "status": "active"}
    sugg = _sugg(status="accepted")
    assert so.apply_follows(_click(follow=False), rows, sugg, {}, _never) == ([], [], [])


def test_click_newer_than_the_acceptance_is_not_replayed(now, src_cfg):
    rows: dict[str, Any] = {"s_1": {"source_id": "s_1", "kind": "rss", "channel": "self", "title": "Zed", "feed_url": FEED, "status": "active"}}
    sugg = _sugg(status="accepted")
    _, _, changed = so.apply_follows(_click(), rows, sugg, {}, _never)
    assert changed  # the newer click is recorded as handled
    rows["s_1"]["status"] = "unsubscribed"
    res, new, _ = so.apply_follows(_click(), rows, sugg, {}, _never)
    assert res[0]["status"] == "dropped" and not new


class FakeStore:
    """The two registry tables in memory, for the commands."""
    def __init__(self, sources, suggestions):
        self.t: dict[str, dict[str, Any]] = {"sources": {r["source_id"]: r for r in sources},
                                             "source_suggestions": {s["origin_key"]: dict(s, story_ids="[]") for s in suggestions}}

    def select_all(self, table, cols, order):
        return [{c: r.get(c) for c in cols} for r in self.t[table].values()]

    def insert_rows(self, table, cols, rows, keys):
        for r in rows: self.t[table][r[cols.index(keys[0])]] = dict(zip(cols, r))


@pytest.mark.parametrize("drop", [lambda: so.cmd_unfollow("s_1"), lambda: so.cmd_dismiss("zed.dev")])
def test_old_click_does_not_undo_unfollow_or_dismiss(now, src_cfg, monkeypatch, drop):
    row = {"source_id": "s_1", "kind": "rss", "channel": "self", "title": "Zed", "feed_url": FEED, "origin_key": "zed.dev", "status": "active"}
    cs = FakeStore([row], _sugg().values())
    monkeypatch.setattr(so, "_cs", lambda: cs)
    drop()
    rows: dict[str, so.Source] = {r["source_id"]: {**r, "status": "unsubscribed"} for r in so.load_sources()}
    res, new, _ = so.apply_follows(_click(), rows, {s["origin_key"]: s for s in so.load_suggestions()}, {}, _never)
    assert res[0]["status"] == "dropped" and not new


def test_unfollow_refuses_feedbin_sources(monkeypatch):
    cs = FakeStore([{"source_id": "s_1", "kind": "rss", "channel": "feedbin", "title": "Zed", "feed_url": FEED, "status": "active"}], [])
    monkeypatch.setattr(so, "_cs", lambda: cs)
    with pytest.raises(SystemExit): so.cmd_unfollow("s_1")
    assert cs.t["sources"]["s_1"]["status"] == "active"


def test_rows_by_feed_links_self_rows_but_prefers_feedbin():
    own: so.Source = {"source_id": "a", "kind": "rss", "channel": "self", "feed_url": FEED}
    fb: so.Source = {"source_id": "b", "kind": "rss", "channel": "feedbin", "feed_url": FEED + "/"}
    mail: so.Source = {"source_id": "c", "kind": "newsletter", "channel": "self", "feed_url": "mailto:x@y.z"}
    assert list(so.rows_by_feed([own, mail]).values()) == [own]
    assert list(so.rows_by_feed([fb, own]).values()) == [fb]
