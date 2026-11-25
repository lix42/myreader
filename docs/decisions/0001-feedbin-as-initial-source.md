# 0001: Feedbin API as the initial source

Date: 2026-11-25 · Status: accepted

## Context
Feedbin has been the feed and newsletter reader for years: 499 subscriptions, many of them dead. Monitoring each
subscription is wasteful. A self-hosted RSS fetcher and newsletter receiver may come later.

## Decision
- Pull **entries**, not subscriptions: `GET /v2/entries.json?since=<cursor>`. Dead feeds produce no entries, so they cost nothing.
- **Read-only**: the client only issues GETs and never mutates read/star state.
- **Auth**: Feedbin v2 only supports HTTP Basic with the account password. Credentials live in `feedbin.env` on the Mac
  (gitignored, mode 600) and are never printed or sent to the cloud. Runs execute in the Mac VM.

## API facts learned (2026-11-25)
- Pagination is in a non-standard **`Links`** response header (not `Link`). `X-Feedbin-Record-Count` holds the total.
- Paging is by page number, so it drifts while new entries arrive (4,200 rows for 4,216 records, with 18 duplicates).
  Use a `created_at` cursor with overlap and dedupe by `id`.
- `since` filters on `created_at`. Re-imported archives look new (12% of a 60-day window), so also filter on `published`.
- About 1.3 MB per 100 entries with full content.
- Newsletter entries have URLs on `newsletters.feedbinusercontent.com`.

## Consequences
The routine depends on the Mac being awake with the Claude desktop app running. Accepted for now (see 0004).
