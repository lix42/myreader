---
title: Summaries from the full article, read by Haiku
status: doing
deps: []
summary: reader.py fetches each candidate's article and has Haiku write the 2-3 sentence summary; only the summary is kept (0017).
---
# Summaries from the full article, read by Haiku

## Goal

Summaries come from the article itself, not from the feed's snippet, so Li isn't trusting other people's words.
Only the summary is kept; article text is never stored (0017).

## Design

`reader.py` (RUNBOOK 5a) after `candidates`: fetch, extract the post text, Haiku 5.5 via the Anthropic API with no
tools, `prompts/summarize.md`. Writes `data/runs/D/read.json`; `finalize` prefers it over the classify summary.
Unknown until the first real run: how many sites block or need JavaScript (`no_article`, `http_403`).

## How to Verify

- `pytest tests/test_reader.py` (no network).
- Li adds the `api.anthropic.com` network secret and `ANTHROPIC_API_KEY=proxy-injected` to TechDaily (docs/setup.md).
- First scheduled run after merge: `reader.py` reports most candidates summarized, and the digest cards carry the
  article summaries.
