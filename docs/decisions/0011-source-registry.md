# 0011: Source registry in D1, following sources, and suggestions from feedback

Date: 2026-12-02 · Status: accepted. Settles 0005's open "source registry format" and narrows 0001's GET-only rule.

## Context
- The sources were only Feedbin's subscription list: 499 subscriptions, many dead (0001), with tiers keyed by feed
  title in `tiers.json`. Nothing recorded which sources are live, how often they post, or why they were added.
- Li keeps finding new sources and wants to follow an RSS feed end to end by naming it, without editing config.
- Feedbin will be replaced (0005). The list of what we collect has to exist outside Feedbin first.
- Li wants to see on the digest how a story reached us (RSS, newsletter, HN, later social) and whether its site is
  already followed, and wants liked stories to point at feeds worth following.
- First sync (2026-12-02): 499 subscriptions, 137 of them newsletters; 104 active, 42 slow, 71 dormant, 282 dead.

## Decision
- **Registry in D1** (`migrations/0002_sources.sql`): `sources` has one row per channel (`rss`, `newsletter`,
  later `social`) with title, feed and site URL, `origin_key`, publisher, tier, Feedbin ids, `status`, when and
  how it was added, `last_entry_at`, `cadence_days`, `entries_90d`. Rows are never deleted. A subscription that leaves
  Feedbin becomes `unsubscribed`. `source_suggestions` holds proposed origins.
- **Status** from the newest entry's published date: `active` ≤ 45 days, `slow` ≤ 180, `dormant` ≤ 730, else
  `dead` (`signals.json` → `sources.status_days`). Activity comes from Feedbin: the run's entries window every day,
  plus the newest 10 entries of every feed once a week (`/v2/feeds/<id>/entries.json`, about 12 s for all feeds).
- **Origin key**: who published a URL. Normally the host; on platforms, host plus the author or project path
  (`github.com/owner/repo`, `medium.com/@user`, `devblogs.microsoft.com/typescript`). A story's origin matches a source
  through it. Newsletters whose sender domain says nothing (Substack, beehiiv, Gmail) learn their origin from the posts
  they carry.
- **Tiers**: `tiers.json` by title still wins. A source added through the registry carries its own tier, which
  `extract` uses when the title isn't listed. Adding a source therefore needs no commit.
- **Following** (`sources.py lookup` / `add` / `add-newsletter`, skill `follow-source`, Sonnet): checks the registry
  and Feedbin, discovers and validates the feed, then subscribes it. The Feedbin GET-only rule gets one exception:
  `POST /v2/subscriptions.json` from `sources.py add`, for a feed Li asked for. The scheduled run never subscribes.
  Newsletters without a public feed are registered as `pending`. Li signs up with the Feedbin address and confirms,
  and `sync` links the first issue to the pending row.
- **Suggestions** (`sources.py suggest`, every run): feedback per origin (👍 3, open 1, 👎 −3, seen −0.5) on stories
  whose origin no live source covers. At 2 or more, feed discovery runs. It tries the platform feed, the page's
  `<link rel=alternate>`, the section and site root, then common paths. A validated feed with posts is `proposed`,
  otherwise `no_feed` (retried after 30 days). Social origins are recorded as `deferred` until social tracking
  exists (0005). If the only feed we follow for an origin went quiet and the site has a different one, that is
  proposed as a replacement.
- **Digest**: each card gets `via` (the channels that surfaced it: `{name, kind}` with kind rss | newsletter | hn |
  lobsters) and `origin` (`{key, status: followed | new | silent | pending, feed?}`). The digest gets
  `source_suggestions`. Arriving through an RSS feed does not make an origin followed, because link blogs post other
  sites' URLs.

## Consequences
- D1 gets a third writer, `sources.py`, limited to the two registry tables. `sync` and `suggest` are idempotent and
  only write changed rows.
- The registry is the seed for the self-hosted fetcher (0005): `feed_url`, status and cadence are what it needs. For
  newsletters, `feed_url` is Feedbin's per-sender pseudo-URL (`http://<sender-domain>?<hash>`), so newsletters will
  need re-subscribing to the new receiver.
- Suggestions only use feedback, so they can't find sources for stories Li never sees. The page's "not followed"
  marker covers the rest by hand.
- Next steps, not built: a Follow/Dismiss button on the page (a `follows` collection the run acts on), pruning dead
  subscriptions (Li's call), social accounts (0005).
