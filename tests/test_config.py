"""The JSON config files the pipeline and the fetcher Worker read at import or build time."""
import json
import os
from collections import Counter

import pytest

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))


@pytest.mark.parametrize("name", ["signals.json", "tiers.json", "interests.json", "cloud.json"])
def test_config_parses(name):
    with open(os.path.join(ROOT, name)) as f:
        assert isinstance(json.load(f), dict)


def test_tiers_shape():
    import pipeline as pl
    for t in pl.TIER_NAMES:
        assert all(isinstance(x, str) for x in pl.TIERS.get(t, [])), t


def test_each_feed_is_in_one_tier():
    import pipeline as pl
    listed = [x for t in pl.TIER_NAMES for x in pl.TIERS.get(t, [])]
    assert sorted(x for x, n in Counter(listed).items() if n > 1) == []


def test_thresholds_present():
    import pipeline as pl
    for k in ("window_days", "max_total", "tail_max", "t3_ext_points", "hn_min_points_channel"):
        assert isinstance(pl.TH[k], (int, float)), k


def test_interest_values_in_range():
    with open(os.path.join(ROOT, "interests.json")) as f:
        stated = json.load(f).get("stated", {})
    bad = {k: v for k, v in stated.items() if not (isinstance(v, (int, float)) and -1 <= v <= 1)}
    assert not bad
