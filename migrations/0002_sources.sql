-- 0011: the source registry. One row per channel we collect (an RSS/Atom feed, a newsletter, later a social account),
-- written only by sources.py. Rows are never deleted: a source that leaves Feedbin becomes status 'unsubscribed'.
CREATE TABLE sources (
  source_id TEXT PRIMARY KEY,           -- opaque id, stable across channels (s_ + hash)
  kind TEXT NOT NULL,                   -- rss | newsletter | social
  title TEXT,
  feed_url TEXT,                        -- RSS/Atom/JSON feed, or for Feedbin newsletters the sender pseudo-URL
  site_url TEXT,                        -- home page, or the sign-up page of a pending newsletter
  origin_key TEXT,                      -- host, or host/<author|owner/repo> on platforms (signals.json sources.platform_hosts)
  publisher TEXT,                       -- signals.json publisher group, else the title
  tier TEXT,                            -- effective tier: tiers.json by title wins, else set by `sources.py add`
  channel TEXT NOT NULL,                -- where it is collected today: feedbin (later: self)
  feedbin_subscription_id INTEGER,
  feedbin_feed_id INTEGER,
  status TEXT NOT NULL,                 -- active | slow | dormant | dead | unchecked | pending | unsubscribed
  added_at TEXT NOT NULL,               -- subscribed (Feedbin created_at) or registered
  added_via TEXT NOT NULL,              -- feedbin (found in the account) | li | suggestion
  last_entry_at TEXT,                   -- newest entry's published time
  cadence_days REAL,                    -- median gap between the last <=10 entries of the past year
  entries_90d INTEGER,                  -- entries in the last 90 days among the last 10 (10 means at least 10)
  checked_at TEXT,
  removed_at TEXT,
  note TEXT
);
CREATE INDEX sources_origin ON sources (origin_key);
CREATE INDEX sources_feedbin ON sources (feedbin_subscription_id);
-- Origins of stories Li liked that no source covers; proposed to Li, never subscribed automatically.
CREATE TABLE source_suggestions (
  origin_key TEXT PRIMARY KEY,
  kind TEXT NOT NULL,                   -- rss | social
  status TEXT NOT NULL,                 -- proposed | no_feed | deferred (social) | accepted | dismissed
  feed_url TEXT,
  site_url TEXT,
  title TEXT,
  signal REAL NOT NULL,                 -- summed feedback (upvote 3, open 1, downvote -3)
  story_ids TEXT NOT NULL,              -- JSON list
  first_suggested TEXT NOT NULL,
  last_suggested TEXT NOT NULL,
  checked_at TEXT,
  note TEXT
);
