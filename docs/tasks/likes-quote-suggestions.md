---
title: Suggest quotes with Sonnet
status: todo
deps: [likes-page-editor]
summary: The run prepares up to 3 word-for-word quotes per main story for the editor (0026)
---
# Suggest quotes with Sonnet

## Goal

Opening the quote editor on a main story offers up to three passages worth quoting, all exactly as the article has them.

## Design

- A step after `finalize`, reusing `reader.py`'s fetching, link filters and article extraction. Main stories only (median 12.5 a digest, 22 at most so far), not the tail.
- Sonnet 5.6, no tools, model and limits in `signals.json`, prompt in `prompts/`. Up to 3 passages of at most 300 characters.
- Code keeps a passage only when it appears word for word in the extracted text, after collapsing whitespace.
- Write them as `quotes` on the card in `digest.json`. Article text stays in memory.
- Resumable within the 150 s step limit. Without a key or on failure the digest goes out without suggestions.
- Add the short-quote exception to the "never store article text" rule in `CLAUDE.md`, and the step to `RUNBOOK.md`.

## How to Verify

pytest: an altered passage is dropped, an exact one with different line breaks is kept. In a real run, spot-check the suggestions of three stories against their articles, and compare the token cost with the $4 a month estimate.
