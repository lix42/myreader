-- 0012: the self-hosted fetcher (fetcher/, a Cloudflare Worker). It reads `sources` and writes only these two tables.
-- Both are channel-agnostic (`kind`): v1 fills them from RSS; email, social and pages without RSS come later.
-- One row per source the fetcher polls: HTTP validators, schedule and health.
CREATE TABLE fetch_state (
  source_id TEXT PRIMARY KEY,           -- sources.source_id
  kind TEXT NOT NULL,                   -- rss (later: newsletter | social | web)
  url TEXT NOT NULL,                    -- sources.feed_url when last fetched; a change resets the validators
  final_url TEXT,                       -- where the last 2xx came from, when a redirect moved the feed
  etag TEXT,
  last_modified TEXT,
  meta TEXT,                            -- JSON, channel-specific (e.g. a social account id); unused by rss
  next_fetch_at TEXT NOT NULL,          -- ISO UTC; due when <= now
  last_fetch_at TEXT,
  last_ok_at TEXT,
  last_http INTEGER,                    -- last HTTP status; 0 = network error or timeout
  last_error TEXT,
  errors INTEGER NOT NULL DEFAULT 0,    -- consecutive failures, drives backoff
  last_new INTEGER NOT NULL DEFAULT 0,  -- items first seen on the last fetch
  last_entry_at TEXT,                   -- newest published time the fetcher has seen
  fetches INTEGER NOT NULL DEFAULT 0,
  not_modified INTEGER NOT NULL DEFAULT 0
);
CREATE INDEX fetch_state_due ON fetch_state (next_fetch_at);
-- Items the fetcher saw. Title, link, author, date and a short plain-text snippet only (what extract uses), never
-- full content. Pruned by the fetcher after fetcher.retention_days (signals.json).
CREATE TABLE fetched_items (
  item_id TEXT PRIMARY KEY,             -- i_ + sha1(source_id + "\n" + guid)[:16]
  source_id TEXT NOT NULL,
  kind TEXT NOT NULL,                   -- rss (later: newsletter | social | web)
  guid TEXT NOT NULL,                   -- guid / id, else link, else title + published
  url TEXT,
  title TEXT,
  author TEXT,
  snippet TEXT,
  published TEXT,                       -- ISO UTC from the feed; null when missing or unparseable
  first_seen_at TEXT NOT NULL,          -- when the fetcher first saw it (Feedbin's created_at)
  baseline INTEGER NOT NULL DEFAULT 0   -- 1 = already in the feed on its first fetch, so not news
);
CREATE INDEX fetched_items_seen ON fetched_items (first_seen_at);
CREATE INDEX fetched_items_source ON fetched_items (source_id, first_seen_at);
