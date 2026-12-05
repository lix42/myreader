---
title: Test D1/R2 state sync with a fake API
status: todo
deps: []
summary: cover state-pull/push, notes and source writes against a stubbed cloudstore
---
# Test D1/R2 state sync with a fake API

## Goal

`state-pull` / `state-push`, `notes-pull` / `notes-push` and the `sources.py` D1 writes have no tests, and a
bug there loses a run's state (0009).

## Design

Stub `cloudstore` (query, insert_rows, delete_rows, select_all, r2_get, r2_put) with an in-memory fake through the
`_cs()` seams in `pipeline.py` and `sources.py`, and point `pipeline.DATA` at a tmp dir. Never call the real API.

## How to Verify

`pytest` covers a pull → change → push round trip and shows only changed rows are written.
