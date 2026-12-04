# 0012: Self-hosted fetcher, v1 polls RSS from the source registry

Date: 2026-12-04 · Status: accepted (v1 built, not deployed). Starts the service 0005 calls for. Narrows 0009's
"state-push and notes-push are the only D1 writers".

## Context
- Everything we read comes through Feedbin (0001). 0005 plans a self-hosted service to replace it: own RSS fetching,
  a newsletter receiver, social tracking, and sites without RSS.
- The D1 registry (0011) already has what a fetcher needs: `feed_url`, `status` and `cadence_days` per source.
- Li set the channel order (2026-12-04): **RSS, then email newsletters, then social feeds, then websites without
  RSS**. v1 is RSS only. The others come later, and the design should leave room for them.
- Li is on Cloudflare Workers Paid, so CPU time per run isn't the binding limit.

## Decision
- **Runtime**: a Cloudflare Worker, `fetcher/` (TypeScript), with a cron every 10 minutes and a D1 binding to the
  `myreader` database in `cloud.json`. No server to keep alive. The later newsletter receiver fits the same Worker
  as an Email Worker (Email Routing).
- **What it polls**: `sources` rows with `kind` in `signals.json` → `fetcher.kinds` (v1: `rss`) and a status in
  `fetcher.statuses` (active, slow, dormant, dead, unchecked; never `pending` or `unsubscribed`), with an http(s)
  `feed_url`. Up to `fetcher.batch` (40) due sources per run, 6 at a time, never-fetched first. It reads the
  registry and doesn't write it: `sources.py` stays the registry's only writer.
- **Schedule** (guesses to tune from `fetch_state`): active feeds every quarter of their posting gap, 1 to 12 h (3 h
  if unknown); slow 12 h; dormant 3 days; dead weekly, so a revived feed is noticed; unchecked 6 h. Errors double
  the interval, up to a week. Retry-After is honored. A stable per-source jitter of up to 10% spreads the load.
- **HTTP**: GET only, conditional (ETag / If-Modified-Since), redirects followed and the final URL fetched next
  time, 15 s timeout, 4 MB cap, charset from the header or XML declaration. The User-Agent names it as a personal
  feed reader.
- **Parsing**: RSS 2.0, RSS 1.0 (RDF), Atom and JSON Feed. Item identity is `source_id` plus guid (or link, or title
  and date). The DOCTYPE is dropped before parsing (no entity expansion).
- **Storage** (`migrations/0003_fetcher.sql`): `fetch_state` (validators, schedule, health per source) and
  `fetched_items`. Both carry a `kind`, so later channels use the same tables. Items keep title, link, author, date
  and a 300-character plain-text snippet, never full content. That is what `extract` uses for RSS posts, and it keeps
  copyrighted text out of storage, as 0009 intended. Items are pruned after `fetcher.retention_days` (30). Items
  older than that are never inserted, so pruning can't make them come back as new.
- **First fetch**: items already in a feed get `first_seen_at` = their published time, so a feed's archive doesn't
  look new (the Feedbin `created_at` quirk). Undated ones are flagged `baseline = 1`.
- **Writers**: the fetcher is D1's fourth writer, limited to `fetch_state` and `fetched_items`, plus pruning its own
  rows by retention. Nothing else writes those tables.
- **Shadow mode first**: the digest keeps reading Feedbin. `selffetch.py status` shows the fetcher's health, and
  `selffetch.py compare` measures its coverage of Feedbin's RSS entries and how much earlier or later it sees them.

## Consequences
- Deploying is a separate step that Li approves: `python3 pipeline.py d1-migrate` (adds the two tables), then
  `npm run deploy` in `fetcher/`. Steps are in `fetcher/README.md`. Until then nothing runs.
- Load at today's registry size (about 360 RSS feeds among the 499 subscriptions, most of them dead or dormant):
  roughly 500 to 1000 feed fetches a day, mostly 304s, and a few thousand D1 rows written a day.
- Cutover (not built): when `compare` shows coverage close to Feedbin's for a week or two, `pipeline.py fetch` reads
  `fetched_items` for RSS (newsletters stay on Feedbin until the receiver exists). `extract` already works from
  title, link and snippet for RSS posts.
- Next channels, in Li's order:
  1. **Email newsletters**: an Email Worker on an address Li routes through Cloudflare. It parses MIME, extracts
     link blocks (the `extract` logic), and holds signup confirmations for Li without following them. Newsletters need
     re-subscribing to the new address.
  2. **Social feeds**: Bluesky (public AppView API) and Mastodon (public API or `@user.rss`) need no login. X,
     Threads and LinkedIn need paid or authenticated access.
  3. **Websites without RSS**: watch a list page for new article links, with an optional CSS selector per site.
  Each is a module under `fetcher/src/channels/` that yields the same items. The registry gets `kind` values
  `newsletter` (channel `self`), `social` and `web`, through `sources.py`.
- Not covered by v1: following a feed whose registry URL is stale (the fetcher records `final_url`; `sources.py`
  doesn't read it back yet), full-text fetching for truncated feeds, title edits to items already stored.
