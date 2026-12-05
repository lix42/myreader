import selffetch

SOURCES = [
    {"source_id": "s_a", "kind": "rss", "feedbin_feed_id": 1, "title": "A"},
    {"source_id": "s_b", "kind": "rss", "feedbin_feed_id": 2, "title": "B"},
    {"source_id": "s_c", "kind": "rss", "feedbin_feed_id": 3, "title": "C (not polled)"},
]


def _fb(feed_id, url, created, published=None):
    return {"feed_id": feed_id, "url": url, "created_at": created, "published": published}


def _item(source_id, url, first_seen, baseline=False, published=None):
    return {"source_id": source_id, "url": url, "first_seen_at": first_seen, "baseline": baseline, "published": published}


def test_compare():
    since = "2026-11-25"
    feedbin = [
        _fb(1, "https://a.example/1", "2026-12-01T12:00:00Z"),
        _fb(1, "https://www.a.example/2/", "2026-12-01T12:00:00Z"),  # matches after canon
        _fb(2, "https://b.example/1", "2026-12-01T00:00:00Z"),
        _fb(2, "https://b.example/missed", "2026-12-01T00:00:00Z"),
        _fb(2, "https://b.example/old", "2026-11-01T00:00:00Z"),  # before the window
        _fb(3, "https://c.example/1", "2026-12-01T00:00:00Z"),  # the fetcher doesn't poll C
    ]
    items = [
        _item("s_a", "https://a.example/1", "2026-12-01T10:00:00Z"),  # 2h ahead of Feedbin
        _item("s_a", "https://a.example/2", "2026-12-01T13:00:00Z"),  # 1h behind
        _item("s_a", "https://a.example/only-mine", "2026-12-01T00:00:00Z"),
        _item("s_b", "https://b.example/1", "2026-11-30T00:00:00Z", baseline=True),  # baseline: no lead time
    ]
    out = selffetch.compare(feedbin, SOURCES, items, since)
    assert out["sources"] == 2
    assert out["feedbin"] == 4
    assert out["matched"] == 3
    assert out["only_self"] == 1
    assert sorted(out["lead_hours"]) == [-1.0, 2.0]
    assert out["worst"] == [("B", 1, 2)]
