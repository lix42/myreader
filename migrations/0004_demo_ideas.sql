-- 0018: the FE demo ideas backlog as a table (replaces the R2 note demo-ideas.md as the source of truth).
-- One row per idea; written only by ideas.py. Rows are never deleted: a dropped idea becomes status 'dropped'.
CREATE TABLE demo_ideas (
  idea_id TEXT PRIMARY KEY,             -- i_ + sha1(canonical source URL)[:10]
  feature TEXT NOT NULL,                -- the web API / platform feature, Markdown inline code allowed
  url TEXT NOT NULL,                    -- the source post (canonical); the dedupe key
  source_title TEXT,
  via TEXT,                             -- the channels that surfaced it, e.g. "Stefan Judis / Cooperpress"
  digest_date TEXT,                     -- the digest that carried the story (YYYY-MM-DD), or the day Li called it out
  story_id TEXT,                        -- the story id in that digest, if any
  why TEXT,                             -- why it is demo-worthy (facts from the source only)
  demo_angle TEXT,                      -- what the demo would show
  status TEXT NOT NULL,                 -- idea | planned | built | dropped
  note TEXT,                            -- free text, e.g. "source list" or a link to the built demo
  added_via TEXT NOT NULL,              -- run | li | backfill
  added_at TEXT NOT NULL,
  updated_at TEXT NOT NULL
);
CREATE UNIQUE INDEX demo_ideas_url ON demo_ideas (url);
