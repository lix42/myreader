from datetime import timedelta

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
    assert (f["format"], f["title"], f["site_url"]) == ("rss", "Blog", "https://b.example/")  # skips empty atom:link
    assert f["items"] == [{"title": "One", "url": "https://b.example/1", "published": "Tue, 01 Dec 2026 12:00:00 GMT"},
                          {"title": "Two", "url": "https://b.example/2", "published": None}]


def test_parse_feed_rdf():
    f = so.parse_feed(RDF)
    assert f["format"] == "rss" and f["title"] == "RDF Blog"
    assert f["items"] == [{"title": "A", "url": "https://r.example/a", "published": "2026-12-01T00:00:00Z"}]


def test_parse_feed_atom():
    f = so.parse_feed(ATOM)
    assert (f["format"], f["title"], f["site_url"]) == ("atom", "Atom Blog", "https://a.example/")
    assert f["items"] == [{"title": "E1", "url": "https://a.example/e1", "published": "2026-11-30T00:00:00Z"}]


def test_parse_feed_json():
    f = so.parse_feed(JSONFEED)
    assert (f["format"], f["title"], f["site_url"]) == ("json", "JSON Blog", "https://j.example/")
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
    rows = [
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
    rows: dict[str, dict] = {}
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


FEEDBIN_ROWS = [
    {"kind": "newsletter", "channel": "feedbin", "status": "active", "title": "Node Weekly",
     "feed_url": "http://cooperpress.com?" + "a" * 40, "origin_key": None},
    {"kind": "newsletter", "channel": "feedbin", "status": "active", "title": "Bytes",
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
    rows = {"s_a": {"source_id": "s_a", "title": "A", "note": None},
            "s_b": {"source_id": "s_b", "title": "B", "note": "parse-checked 2026-12-10: ok"}}
    items = [
        {"source_id": "s_a", "item_id": "i_1", "title": "Confirm your newsletter subscriptions"},
        {"source_id": "s_a", "item_id": "i_2", "title": "A #1: first issue"},
        {"source_id": "s_a", "item_id": "i_3", "title": "A #2"},
        {"source_id": "s_b", "item_id": "i_4", "title": "B #9"},
        {"source_id": "s_unknown", "item_id": "i_5", "title": "not registered yet"},
    ]
    assert [(r["source_id"], it["item_id"]) for r, it in so.first_issues(rows, items)] == [("s_a", "i_2")]
