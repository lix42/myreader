---
name: follow-source
description: Follow a new RSS feed or newsletter for Li's tech digest. Checks whether the site or feed is already tracked, finds and validates its feed, subscribes it in Feedbin and registers it in the D1 source registry with a tier. Use when Li says "follow X", "track this blog", "add this feed/newsletter", pastes a site, post or feed URL to follow, accepts or dismisses a "Sources to consider" suggestion from the digest page, or asks what we follow and what is still live.
argument-hint: <url or name> [more...]
model: sonnet
---

# Follow a source

Li names something to follow; you make it a tracked source end to end. Everything is in `sources.py` (decision
`docs/decisions/0011-source-registry.md`). Run commands from the repo root. Read `CLAUDE.md` first if you haven't.

## Rules
- The only Feedbin write allowed is `python3 sources.py add` for a feed **Li asked for** (by name, URL, or by accepting
  a suggestion). Never unsubscribe, mark read, star, or change anything else in Feedbin. Never call the Feedbin API by hand.
- Never print credentials or env var values. Only the D1 tables `sources` and `source_suggestions` are written, and only
  through `sources.py`.
- Newsletter sign-ups need Li: never fill in sign-up forms, and never open confirmation, subscribe or unsubscribe links.
- No git commit is needed: the registry and the tier live in D1 and take effect on the next digest run.

## Steps, for each thing Li gave
1. **Look it up** (read-only): `python3 sources.py lookup <url>`. It prints JSON:
   `tracked` (registry and Feedbin matches, by feed URL or by site), `candidates` (feeds found and fetched: `ok`,
   `title`, `items`, `last_item_at`, `status`, `latest_titles`), and `error`/`note`.
   If Li gave only a name, find the official site first (search), then look up its URL.
   If it fails with "no such table", run `python3 pipeline.py d1-migrate` once and retry.
2. **Already tracked?** A `match: "feed"` entry whose status isn't `unsubscribed` means it is followed: report its
   title, status and last entry, and stop. If its status is `dormant`/`dead` but a candidate feed is a different
   URL with recent posts, the feed probably moved: tell Li and ask before adding the new one.
   A `match: "origin"` entry means we follow *something* on that site; add a candidate only if it is a different
   blog or section that Li asked for.
3. **Pick the feed** among `ok` candidates with `items > 0`: the site's main posts feed, not comments, tag or
   category feeds (unless Li asked for that section). Prefer the one whose `site_url` matches what Li gave, then
   the most recent `last_item_at`. RSS and Atom of the same site are equivalent; take the first.
   If nothing validates, check the site for a feed link yourself before giving up. Platform feeds:
   `<name>.substack.com/feed`, `buttondown.com/<name>/rss`, Ghost `/rss/`, Medium `medium.com/feed/@<user>`,
   GitHub releases `github.com/<owner>/<repo>/releases.atom`.
4. **Pick the tier** (Li's word wins if Li named one):
   - `t1_frontend`: web platform, browsers, HTML/CSS/JS/TS, frameworks, Node/Deno/Bun, JS tooling, frontend people
     and their releases feeds.
   - `t2_eng_ai`: software engineering at large, AI, Rust/Go/systems, company engineering blogs, releases of
     important non-frontend tools.
   - `t3_keyword_gated`: high-volume general tech news where most posts are off-topic (only keyword hits get in).
5. **Add it**: `python3 sources.py add <feed_url> --tier <tier> --note "<Li's reason, short>"`.
   - It refuses a feed it cannot fetch. Use `--force` only for a feed Feedbin can read but this machine can't
     (for example a host the session network blocks), and say so in the report.
   - Exit code 2 prints Feedbin's `options`: pick one by step 3 and run `add` again with it.
   - It marks a matching suggestion as accepted.
6. **Newsletter with no public feed** (check step 3's platform feeds first: a feed needs no email confirmation):
   `python3 sources.py add-newsletter "<name>" <sign-up url> --tier <tier> --note "..."`. Then tell Li to sign up
   at that page with the **newsletter address on `n.xuli.dev`** (0016; it is in project memory, never in the repo).
   The next weekday run's `sources.py confirm` clicks the confirmation because the pending row matches it, and
   `sources.py sync` registers the sender, which takes over the pending row (it is then closed). Newsletters not yet moved still use the Feedbin newsletter address.
7. **Social accounts** (X, Bluesky, Mastodon, YouTube, LinkedIn): not trackable yet (0005). Say so; add nothing.

## Other requests
- "Not interested" in a suggestion: `python3 sources.py dismiss <origin_key>`.
- Stop following a feed that only our fetcher follows (Follow button on the page, 0024; `channel` is `self`):
  `python3 sources.py unfollow <source_id>` (printed when it was followed, and by `lookup`).
- "What do we follow / what's dead?": `python3 sources.py status` (summary), `status active|slow|dormant|dead|pending`
  (lists), `status dupes` (same title subscribed more than once), `status suggestions`.
  `merged` means followed: another row stands for the same newsletter (0025), and this one is still collected.
  Removing dead feeds is Li's call in Feedbin; never unsubscribe.

## Report
One line per item: **followed** (title, tier, status, about how often it posts from `cadence_days`), **already
tracked** (title, status), **pending newsletter** (what Li must do), or **not possible** (why). Mention any `--force`.
