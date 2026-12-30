import math

import pytest

import pipeline as pl


def _features(**kw):
    f = {"independent_publishers": 1, "hn_points": 0, "lobsters": 0, "primary": 0, "impact": 0.5}
    f.update(kw)
    return f


def test_final_score_known_value():
    # impact 0.5, one publisher at density 1, no attention, not primary:
    # base = 1.5 * 1 = 1.5; score = 2 * 0.5 + 1.5 * (0.2 + 0.4) = 1.9
    assert pl.final_score(_features(), 1) == 1.9


def test_final_score_is_monotonic_in_each_signal():
    base = pl.final_score(_features(), 1)
    assert pl.final_score(_features(impact=0.8), 1) > base
    assert pl.final_score(_features(independent_publishers=2), 1) > base
    assert pl.final_score(_features(hn_points=300), 1) > base
    assert pl.final_score(_features(primary=1), 1) > base


def test_final_score_impact_gates_attention():
    """Attention without substance stays low (0003): huge attention at impact 0 scores below a solid story."""
    hype = pl.final_score(_features(impact=0.0, independent_publishers=10, hn_points=5000, lobsters=100, primary=1), 1)
    solid = pl.final_score(_features(impact=0.8), 1)
    assert hype < solid


def test_final_score_caps_corroboration_and_attention():
    a = pl.final_score(_features(independent_publishers=3, hn_points=999), 1)
    b = pl.final_score(_features(independent_publishers=30, hn_points=10**9), 1)
    assert a == b


def test_final_score_density_discounts_busy_areas():
    assert pl.final_score(_features(independent_publishers=3), 3) < pl.final_score(_features(independent_publishers=3), 1)


def test_pre_score_ignores_channel_publishers():
    s: pl.Story = {"publishers": {"a", "b", "hn", "lobsters"}, "hn": {"points": 99}, "lobsters": {"score": 0}, "primary": True}
    assert pl.pre_score(s) == pytest.approx(2 + 1.0 + 0.6 * math.log1p(99) / math.log(10))


CFG = {"stated": {"react": 1.0, "crypto": -1}}


def test_interest_stated_tag_wins():
    learned = {"react": {"value": -0.9, "n": 50}}
    assert pl.interest_of(["vite", "react"], "frontend", CFG, learned) == (1.0, "react", "stated")
    assert pl.interest_of(["crypto"], "other", CFG, {}) == (-1.0, "crypto", "stated")


def test_interest_strongest_learned_tag():
    learned = {"vite": {"value": 0.3, "n": 4}, "rust": {"value": -0.6, "n": 9}}
    assert pl.interest_of(["vite", "rust"], "tooling", CFG, learned) == (-0.6, "rust", "learned")


def test_interest_area_fallback_needs_enough_data():
    assert pl.interest_of(["x"], "ai", CFG, {"ai": {"value": 0.8, "n": 4}}) == (0.0, None, None)
    assert pl.interest_of(["x"], "ai", CFG, {"ai": {"value": 0.8, "n": 5}}) == (0.4, "ai", "learned-area")


def test_via_of_dedupes_per_publisher_and_channel():
    sources = [
        {"publisher": "cooperpress", "feed": "JavaScript Weekly", "kind": "newsletter_link"},
        {"publisher": "cooperpress", "feed": "Frontend Focus", "kind": "newsletter_post"},  # same publisher + channel
        {"publisher": "cooperpress", "feed": "Cooperpress Blog", "kind": "post"},
        {"publisher": "hn", "kind": "hn"},
    ]
    assert pl.via_of(sources) == [
        {"name": "JavaScript Weekly", "kind": "newsletter", "publisher": "cooperpress"},
        {"name": "Cooperpress Blog", "kind": "rss", "publisher": "cooperpress"},
        {"name": "hn", "kind": "hn", "publisher": "hn"},
    ]


def test_tier_of_prefers_config_then_registry(registry, monkeypatch):
    monkeypatch.setitem(pl.TIERS, "t2_eng_ai", ["Listed Feed"])
    registry["tiers"][42] = "t1_frontend"
    registry["tiers"][43] = "bogus"
    assert pl.tier_of("Listed Feed", 42) == "t2_eng_ai"
    assert pl.tier_of("Unlisted", 42) == "t1_frontend"
    assert pl.tier_of("Unlisted", 43) == "t3_keyword_gated"
    assert pl.tier_of("Unlisted") == "t3_keyword_gated"


def test_tier_of_uses_the_highest_of_two_tiers(registry, monkeypatch):
    for t in ("t2_eng_ai", "t3_keyword_gated", "ignore"): monkeypatch.setitem(pl.TIERS, t, ["Twice Listed"])
    assert pl.tier_of("Twice Listed") == "t2_eng_ai"


def test_origin_info_statuses(registry, src_cfg):
    registry["origins"].update({"a.com": ["active", "dead"], "b.com": ["pending"], "c.com": ["dead"]})
    sugg = {"d.com": {"status": "proposed", "feed_url": "https://d.com/feed"}}
    def status(url): return (pl.origin_info(url, sugg) or {}).get("status")
    assert status("https://a.com/x") == "followed"
    assert status("https://b.com/x") == "pending"
    assert status("https://c.com/x") == "silent"
    assert pl.origin_info("https://d.com/x", sugg) == {"key": "d.com", "status": "new", "social": False, "feed": "https://d.com/feed"}
    assert pl.origin_info("https://news.ycombinator.com/item?id=1", sugg) is None


def test_pre_score_lead_bonus(monkeypatch):
    monkeypatch.setitem(pl.TH, "newsletter_lead_bonus", 0.5)
    s: pl.Story = {"publishers": {"a"}, "hn": {"points": 0}, "lobsters": {"score": 0}, "primary": False}
    assert pl.pre_score({**s, "lead": True}) == pytest.approx(pl.pre_score(s) + 0.5)


def test_homepages_and_inline_links_are_not_primary(monkeypatch):
    monkeypatch.setitem(pl.SIG, "primary_domains", ["vite.dev"])
    monkeypatch.setitem(pl.SIG, "primary_path_patterns", [])
    assert pl.item_is_primary({"url": "https://vite.dev/blog/announcing-vite8"})
    assert not pl.item_is_primary({"url": "https://vite.dev"})
    assert not pl.item_is_primary({"url": "https://vite.dev/"})
    assert not pl.item_is_primary({"url": "https://vite.dev/blog/announcing-vite8", "inline": True})


def test_final_score_lead_bonus_is_gated_by_impact(monkeypatch):
    monkeypatch.setitem(pl.TH, "newsletter_lead_final", 0.5)
    assert pl.final_score(_features(lead=1), 1) == pytest.approx(pl.final_score(_features(), 1) + 0.5 * (0.2 + 0.8 * 0.5), abs=1e-3)
    assert pl.final_score(_features(lead=1, impact=0.0), 1) < pl.final_score(_features(impact=0.5), 1)
