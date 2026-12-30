# 0024: Follow a suggested source from the digest page

Date: 2026-12-30 · Status: proposed. Builds the Follow button 0011 left as a next step.

## Context
- "Sources to consider" (0011) lists feeds behind stories Li liked, but following one meant telling Claude
  `/follow-source <feed>`. Li asked for one click that follows the source in our own fetcher (0012).
- The page is a claude.ai artifact: its only storage is its own database, and it can't call the fetcher or D1 by itself.
  The one way to reach D1 at click time is a Cloudflare connector granted to the page. That is a raw SQL tool for every
  database in the account, other projects' production data included, which CLAUDE.md rules out.

## Decision
- **The click is a request.** The page writes `follows/<id>` in its own database, like a vote. Until the next digest
  it can be undone by pressing again, even if a run has already applied it.
- **The weekday run applies it** (`sources.py follows`, RUNBOOK 2a): a `sources` row with `kind = 'rss'`,
  `channel = 'self'`. The Worker polls it within 10 minutes, with no deploy or migration. Feedbin is never written.
- **The feed comes from our own suggestion** (validated by `suggest`), looked up by origin key, never from the page's
  doc. If the run can't read the feed itself, it is still registered, since the Worker has the open network (0022).
- **Tier** without asking: `tiers.json` by title, else `t1_frontend` when at least half of the liked stories there were
  frontend, else `t2_eng_ai`.
- **Requests are applied once.** The docs stay on the page, so a request older than the suggestion's last decision
  (followed, dismissed) is ignored. A source dropped later with `unfollow` doesn't come back.
- **The digest reports back**: `follows` in `digest.json` says what became of each request.
- **Activity of self feeds** (`last_entry_at`, status, cadence) comes from the fetcher's tables in `sync`, because
  Feedbin doesn't know them. If such a feed is later subscribed in Feedbin, `sync` keeps the same row, and
  unsubscribing it there then stops our fetcher too.

## Consequences
- A click takes effect at the next weekday run, not at once, and the
  source's posts from the last few days (`window_days`) can appear from the run after that. Asking Claude in the run's
  session applies it sooner.
- A source followed this way has no copy in Feedbin, so its posts reach the digest only through the fetcher read path
  (0023). Until that is live they collect in D1 (30 days) without showing.
- The page has no Dismiss button yet; `sources.py dismiss` still does that.
