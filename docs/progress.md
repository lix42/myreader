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

## haiku-article-summaries

**Status:** in progress
**Updated:** 2026-12-08

- 2026-12-08: filed. Goal: Fetch each summary-eligible candidate's article, have a fast model (Haiku) read it and write the 2-3 sentence summary; keep only the summary, never the article body in D1/R2. Fit to the Agent SDK app's structure.
- 2026-12-08: Built reader.py, prompts/summarize.md and decision 0017; finalize prefers article summaries. Waiting on the API key in TechDaily for a real run.
