-- 0009: pipeline state that must survive between runs. Raw feed content is never stored here.
-- Mirrors the local files under data/ (see pipeline.py STATE_TABLES); `record` keeps the full JSON row.
CREATE TABLE kv (key TEXT PRIMARY KEY, value TEXT NOT NULL);
CREATE TABLE story_state (story_id TEXT PRIMARY KEY, first_seen TEXT NOT NULL, reported TEXT NOT NULL);
CREATE TABLE stories (run TEXT NOT NULL, story_id TEXT NOT NULL, seq INTEGER NOT NULL, url TEXT, title TEXT, area TEXT,
  score REAL, muted INTEGER, sources TEXT, record TEXT NOT NULL, PRIMARY KEY (run, story_id));
CREATE INDEX stories_story ON stories (story_id);
CREATE TABLE feedback (seq INTEGER PRIMARY KEY, ts TEXT NOT NULL, kind TEXT NOT NULL, story_id TEXT NOT NULL,
  vote INTEGER, digest_date TEXT, record TEXT NOT NULL);
CREATE INDEX feedback_story ON feedback (story_id);
CREATE TABLE interests_learned (tag TEXT PRIMARY KEY, value REAL NOT NULL, n INTEGER NOT NULL);
CREATE TABLE url_cache (url TEXT PRIMARY KEY, target TEXT);
