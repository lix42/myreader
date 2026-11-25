# 0006: Per-story thumbs up/down feedback

Date: 2026-11-25 · Status: accepted (how to use it: deferred)

## Decision
- Each story on the digest page has 👍 / 👎 buttons. A second click on the same button clears the vote.
- **Capture**: the page uses the artifact `db` capability. Votes are written to `votes/<story_id>` as
  `{vote: 1|-1|0, digest_date, updatedAt}`. Only the owner can write; the page is private. No local server is needed.
- **Record of truth (local)**: at the start of each scheduled run, Claude reads votes changed since the last sync
  (`db_query` on `votes` ordered by `updatedAt`) and appends them as events to `data/feedback.jsonl` on the Mac:
  `{ts, story_id, vote, digest_date, canonical_url, title, area, score, features}`.
  - Every change is stored as an event, never overwritten, so a flip from 👍 to 👎 is itself a signal.
  - The story's features are copied in from `data/stories.jsonl` (the scored log in 0003) at sync time, so later
    training can use them directly without joining files.
- `data/` stays out of git for now (it is personal reading data). This can be revisited.

## Why not a local server now
The artifact db already persists votes and Claude can read them back, so a server would only add an always-on process.
Revisit when 0005's self-hosted service exists. Then the page could post to it directly, and the db becomes a fallback.

## Known limits
- Votes reach the local file only on the next run (worst case over a weekend: Friday's votes sync on Monday).
- A vote needs a signed-in view of the page.
