# myreader — Progress Log

How each task is actually being carried out. One `##` section per task; append entries, don't rewrite them.

## dedupe-tier-lists

**Status:** not started
**Updated:** 2026-12-04

- 2026-12-04: filed. Goal: AWS Architecture Blog is in both t2_eng_ai and t3_keyword_gated in tiers.json

## type-signatures

**Status:** not started
**Updated:** 2026-12-04

- 2026-12-04: filed. Goal: mypy only checks bodies today; add signatures module by module, then tighten the config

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

**Status:** not started
**Updated:** 2026-12-08

- 2026-12-08: filed. Goal: Pragmatic Engineer x3 and Kent C. Dodds x3 rows; cadence_days 0 / 0.03 for multi-post newsletters

## fetcher-broken-feeds

**Status:** not started
**Updated:** 2026-12-08

- 2026-12-08: filed. Goal: GitHub Engineering 404, Polygon 404, egghead 403, React Native Radio timeout, HugoGiraudel over 4 MB cap

## ajaxian-feed-hijacked

**Status:** not started
**Updated:** 2026-12-08

- 2026-12-08: filed. Goal: The 'Front Page – Ajaxian' feed URL now serves an unrelated enterprise IT news site (~10 posts a day); mark it dead or tier it ignore, with Li's OK

## cron-app

**Status:** not started
**Updated:** 2026-12-08

- 2026-12-08: filed. Goal: Parked spike: GitHub Actions cron + daily.py + Claude API, digest page on a D1-backed Worker (docs/findings/2026-12-08-cron-app-spike.md)

## email-pilot

**Status:** in progress
**Updated:** 2026-12-09

- 2026-12-08: filed. Goal: Set up n.xuli.dev routing, bucket and Feedbin forward; move 5-10 newsletters; compare against Feedbin for 1-2 weeks
- 2026-12-09: 2026-12-09: receiver merged (PR #14) and deployed; bucket, n.xuli.dev routing, rule to the Worker, Feedbin destination (verification pending) and FEEDBIN_FORWARD_TO secret set up. Waiting on Li to verify the forward in Feedbin and sign up the pilot newsletters.

## email-cutover

**Status:** not started
**Updated:** 2026-12-08

- 2026-12-08: filed. Goal: pipeline.py fetch reads self-received issues from fetched_items + R2 in Feedbin's entry shape; confirm strip on the page; stop forwarding

## link-pending-self-newsletters

**Status:** not started
**Updated:** 2026-12-10

- 2026-12-10: filed. Goal: add-newsletter rows stay pending when the issues arrive by email (sync only links Feedbin subscriptions); link them via confirm_match in merge_self_newsletters

## haiku-article-summaries

**Status:** in progress
**Updated:** 2026-12-08

- 2026-12-08: filed. Goal: Fetch each summary-eligible candidate's article, have a fast model (Haiku) read it and write the 2-3 sentence summary; keep only the summary, never the article body in D1/R2. Fit to the Agent SDK app's structure.
- 2026-12-08: Built reader.py, prompts/summarize.md and decision 0017; finalize prefers article summaries. Waiting on the API key in TechDaily for a real run.
