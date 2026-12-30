---
title: Take feed activity from our fetcher
status: todo
deps: []
summary: sources.py sync computes status and cadence from Feedbin entries, and the fetcher schedules by them
---
# Take feed activity from our fetcher

## Goal

Feed status and cadence come from what our fetcher saw, so scheduling no longer depends on Feedbin.

## Design

`sources.py sync` derives `last_entry_at`, `cadence_days` and `status` from Feedbin entries, and `fetcher/src/schedule.ts` uses them. Compute them from `fetch_state` and `fetched_items` instead; items are kept 30 days, so slower feeds need the stored `last_entry_at`. A revived feed also waits out its old 3-day or 7-day interval: make it due when its status changes.

## How to Verify

With Feedbin's activity check off, statuses match the current registry except for explained differences.
