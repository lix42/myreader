# myreader — Progress Log

How each task is actually being carried out. One `##` section per task; append entries, don't rewrite them.

## dedupe-tier-lists

**Status:** done
**Updated:** 2026-12-30

- 2026-12-04: filed. Goal: AWS Architecture Blog is in both t2_eng_ai and t3_keyword_gated in tiers.json
- 2026-12-30: Li decided: the highest tier wins, other entries are ignored. `tier_of` already did that, so AWS Architecture Blog stays t2_eng_ai; dropped its t3 entry (the only duplicate). Tests: no feed in two tiers, and the highest wins.

## type-signatures

**Status:** done
**Updated:** 2026-12-30

- 2026-12-04: filed. Goal: mypy only checks bodies today; add signatures module by module, then tighten the config
- 2026-12-30: Every function in the 8 root modules has a signature and disallow_untyped_defs is on for them. TypedDicts: sources.Source, sources.Suggestion, pipeline.Story; other JSON/D1 records are pipeline.Row (dict[str, Any]). mypy found reader.py counting futures instead of story ids, so the read step always reported 0 summarized, 0 failed; fixed with a test. New root modules must be added to the mypy override in pyproject.toml.

## test-state-sync

**Status:** not started
**Updated:** 2026-12-04

- 2026-12-04: filed. Goal: cover state-pull/push, notes and source writes against a stubbed cloudstore

## fetcher-new-item-check

**Status:** done
**Updated:** 2026-12-08

- 2026-12-08: filed. Goal: 12-07 logged 79 new items vs ~35-47 on other days; confirm no re-baseline or dedup gap counted old items as new
- 2026-12-08: Checked on Li's Mac (read-only D1). The 12-07 spike is real: 72 of 79 items were published that day (The Verge 21, Ajaxian 12, Zapier 10). Separate bug found: 37 items since 12-05 were first seen 48 h+ after publishing (LogRocket's Nov archive, SitePoint, Use React Native). Cause: a source whose first fetch failed had a fetch_state row, so its first successful fetch wasn't treated as a first fetch and its archive counted as new. Fixed in poll.ts (first fetch = no last_ok_at, or a changed feed URL) with a regression test.

## registry-dupes-cadence

**Status:** done
**Updated:** 2026-12-30

- 2026-12-08: filed. Goal: Pragmatic Engineer x3 and Kent C. Dodds x3 rows; cadence_days 0 / 0.03 for multi-post newsletters
- 2026-12-30: New status `merged` (0025): sync keeps one live row per newsletter title and marks the others; entries are still collected. Cadence counts newsletter emails within 12 h as one issue, and is never 0. Checked read-only against the live registry: 12 rows merge across 9 newsletters, and no live newsletter has a cadence under a day. Rows change at the next sync, cadences within a week of it.

## fetcher-broken-feeds

**Status:** not started
**Updated:** 2026-12-08

- 2026-12-08: filed. Goal: GitHub Engineering 404, Polygon 404, egghead 403, React Native Radio timeout, HugoGiraudel over 4 MB cap

## ajaxian-feed-hijacked

**Status:** done
**Updated:** 2026-12-30

- 2026-12-08: filed. Goal: The 'Front Page – Ajaxian' feed URL now serves an unrelated enterprise IT news site (~10 posts a day); mark it dead or tier it ignore, with Li's OK
- 2026-12-30: Li OK'd retiring it. It has been in tiers.json `ignore` since phase 0, so the digest never read it, but the Worker still polled it hourly. The Worker now skips every feed with tier `ignore`, and `selffetch.py status` leaves them out. Not unsubscribed in Feedbin (hard rule).

## cron-app

**Status:** not started
**Updated:** 2026-12-08

- 2026-12-08: filed. Goal: Parked spike: GitHub Actions cron + daily.py + Claude API, digest page on a D1-backed Worker (docs/findings/2026-12-08-cron-app-spike.md)

## email-pilot

**Status:** done
**Updated:** 2026-12-30

- 2026-12-08: filed. Goal: Set up n.xuli.dev routing, bucket and Feedbin forward; move 5-10 newsletters; compare against Feedbin for 1-2 weeks
- 2026-12-09: 2026-12-09: receiver merged (PR #14) and deployed; bucket, n.xuli.dev routing, rule to the Worker, Feedbin destination (verification pending) and FEEDBIN_FORWARD_TO secret set up. Waiting on Li to verify the forward in Feedbin and sign up the pilot newsletters.
- 2026-12-30: Compared Dec 9-30: all 11 issues from the 7 moved senders arrived, with the same extracted link titles as Feedbin's copy
- 2026-12-30: Done. 7 senders moved (JavaScript Weekly, Frontend Focus, React Status, Node Weekly, Golang Weekly, This Week In React, Web Tools Weekly) and ran Dec 10-30, past the planned 1-2 weeks. All 11 issues arrived and matched Feedbin's copy. The newsletter mode for selffetch.py compare was not built: dry-run (0023) reports issues that never arrived. Not tried: CSS Weekly, TLDR and a Substack sender; put them in email-cutover's first batch.

## email-cutover

**Status:** not started
**Updated:** 2026-12-30

- 2026-12-08: filed. Goal: pipeline.py fetch reads self-received issues from fetched_items + R2 in Feedbin's entry shape; confirm strip on the page; stop forwarding
- 2026-12-30: Reading built with 0023 (selffetch.py pull, read_from.newsletter); left: switch the setting, the confirm strip, stop forwarding, move the other senders

## link-pending-self-newsletters

**Status:** done
**Updated:** 2026-12-30

- 2026-12-10: filed. Goal: add-newsletter rows stay pending when the issues arrive by email (sync only links Feedbin subscriptions); link them via confirm_match in merge_self_newsletters
- 2026-12-30: Done. merge_self_newsletters: a new sender row takes over the pending row confirm_match pairs with it (name first, then domain or List-Id), keeping its title, tier, site and origin; the pending row is closed as unsubscribed with a note naming the sender row. confirm runs after sync, so confirm_source still counts the closed row as Li's request. While Feedbin gets a forwarded copy, sync may link the pending row to Feedbin first (0016 amendment).

## haiku-article-summaries

**Status:** done
**Updated:** 2026-12-30

- 2026-12-08: filed. Goal: Fetch each summary-eligible candidate's article, have a fast model (Haiku) read it and write the 2-3 sentence summary; keep only the summary, never the article body in D1/R2. Fit to the Agent SDK app's structure.
- 2026-12-08: Built reader.py, prompts/summarize.md and decision 0017; finalize prefers article summaries. Waiting on the API key in TechDaily for a real run.
- 2026-12-30: Done. MYREADER_ANTHROPIC_API_KEY verified 2026-12-15 (#20). In D1, average summary length went from 87 characters (Dec 15) to 365 (Dec 16) and has stayed at 339-463 since; 88% of the stories classified Dec 28-30 have one. On Dec 17 all 18 digest cards had one, and three checked against their articles were accurate.

## fetcher-read-path

**Status:** in progress
**Updated:** 2026-12-30

- 2026-12-30: filed. Goal: selffetch.py pull + read_from switch + daily dry-run beside Feedbin (0023)
- 2026-12-30: Built and run against live data (read-only): today's 4 cards all kept. Backtest Dec 15-30: 93 of 94 feed or newsletter cards were in the fetcher at run time, 1 late. Left: watch the first weekday dry runs.

## fetcher-rss-cutover

**Status:** not started
**Updated:** 2026-12-30

- 2026-12-30: filed. Goal: After a few days of dry runs, set read_from.rss to self, with Li's OK

## fetcher-prerun-refresh

**Status:** in progress
**Updated:** 2027-01-01

- 2026-12-30: filed. Goal: About 1 in 10 posts reach the fetcher after the run Feedbin made; poll active feeds shortly before 8:40 AM PT
- 2027-01-01: Healthy active feeds and release feeds come due at 8:00 AM PT on weekdays (`fetcher.prerun`, 0027), and active feeds go first in every batch. By the fetcher's own data since Dec 9, 157 of 773 active-feed posts missed their run; 14 of those were published after 8:00. Still to check after the deploy: the first weekday refresh in the Worker's state.

## registry-activity-from-fetcher

**Status:** not started
**Updated:** 2026-12-30

- 2026-12-30: filed. Goal: sources.py sync computes status and cadence from Feedbin entries, and the fetcher schedules by them

## likes-page-editor

**Status:** done
**Updated:** 2026-12-30

- 2026-12-30: filed. Goal: Inline editor for one quote and one note per story, hidden until asked for (0026)
- 2026-12-30: Editor built in `page/digest.html` and published. The editor's element is built once and moved into each redraw; focus and selection are read before the rows are built, because moving the element drops focus. Redraws wait during an IME composition. Links appear only after the store has answered, so an editor never starts blank over a saved note. A failed save turns back into a draft.
  For likes-data-sync: `quote` and `note` are empty strings when cleared, and annotation docs are never deleted. For likes-quote-suggestions: the editor reads `card.quotes`, a list of up to 3 strings.
  Found on the way: `stories.map(storyRow)` passed the index as `tail`, so since 2026-12-05 every main story but the first in its section was drawn in the compact style and not recorded as seen. Fixed; "seen, not opened" had been missing from the learned interests since then.
  Checked with Playwright against a stand-in database holding two real digests. Not yet checked by Li on the live page.

## likes-data-sync

**Status:** not started
**Updated:** 2026-12-30

- 2026-12-30: filed. Goal: annotations table in myreader, a separate myreader-likes D1, and a run step that keeps it in step (0026)

## likes-quote-suggestions

**Status:** not started
**Updated:** 2026-12-30

- 2026-12-30: filed. Goal: The run prepares up to 3 word-for-word quotes per main story for the editor (0026)

## likes-site

**Status:** not started
**Updated:** 2026-12-30

- 2026-12-30: filed. Goal: TanStack Start app in site/: list by day, tags, search and the design system, on local sample data (0026)

## likes-launch

**Status:** not started
**Updated:** 2026-12-30

- 2026-12-30: filed. Goal: CI deploy, custom domain, two redirects, Cloudflare Access sign-in, and the first copy of existing likes (0026)

## likes-go-public

**Status:** not started
**Updated:** 2026-12-30

- 2026-12-30: filed. Goal: Remove the sign-in once Li has looked through the site and says so (0026)
