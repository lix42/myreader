---
title: Read the digest from our fetcher, dry run first
status: doing
deps: []
summary: selffetch.py pull + read_from switch + daily dry-run beside Feedbin (0023)
---
# Read the digest from our fetcher, dry run first

## Goal

The digest can take RSS posts and newsletter issues from our fetcher, and each run shows what would change if it did, while Feedbin stays the live source.

## Design

Decision 0023: `selffetch.py pull`, `signals.json` → `read_from`, `selffetch.py dry-run`.

## How to Verify

A weekday run reports the dry-run line; `pytest tests/test_read_from_fetcher.py` passes.
