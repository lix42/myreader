"""Shared fixtures. The modules under test read config (signals.json, tiers.json) at import and keep it in module
globals; tests that depend on a config value patch it here instead of relying on the live tuning, so retuning the
JSON files never breaks a test."""
from datetime import datetime, timezone

import pytest

import pipeline as pl
import sources

FIXED_NOW = datetime(2026, 12, 1, 12, 0, tzinfo=timezone.utc)


@pytest.fixture
def now(monkeypatch):
    """Freeze the module-level NOW that sources.py ages and statuses are measured from."""
    monkeypatch.setattr(sources, "NOW", FIXED_NOW)
    return FIXED_NOW


@pytest.fixture
def registry(monkeypatch):
    """An empty local source registry, so tier_of / origin_info never read data/sources.json."""
    reg: dict[str, dict] = {"tiers": {}, "origins": {}}
    monkeypatch.setattr(pl, "_REG", reg)
    return reg


@pytest.fixture
def src_cfg(monkeypatch):
    """A small, fixed sources config (signals.json "sources"). pl.SRC and sources.SRC are the same dict."""
    cfg = {
        "platform_hosts": {"github.com": 2, "medium.com": 1, "dev.to": 1, "substack.com": 1, "bsky.app": 2, "github.io": 0},
        "social_hosts": ["bsky.app", "x.com"],
        "aggregator_hosts": ["news.ycombinator.com", "t.co"],
        "feed_hosts": ["feeds.feedburner.com"],
        "mail_hosts": ["substack.com", "buttondown.com"],
        "status_days": {"active": 45, "slow": 180, "dormant": 730},
    }
    for k, v in cfg.items():
        monkeypatch.setitem(pl.SRC, k, v)
    return cfg


@pytest.fixture
def sig_cfg(monkeypatch):
    """A small, fixed link-filter config (signals.json top level)."""
    cfg = {
        "primary_domains": ["react.dev", "webkit.org"],
        "primary_path_patterns": [r"github.com/[^/]+/[^/]+/releases"],
        "skip_link_text": ["unsubscribe", "view in browser", "share", "sponsor this"],
        "skip_url_patterns": ["unsubscribe", "/share", "mailto:"],
        "skip_domains": ["cooperpress.com", "apple.com/podcasts"],
        "resolve_hosts": ["substack.com", "frontendfoc.us"],
    }
    for k, v in cfg.items():
        monkeypatch.setitem(pl.SIG, k, v)
    return cfg
