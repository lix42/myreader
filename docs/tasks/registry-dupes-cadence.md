---
title: Fix registry duplicates and zero cadence
status: done
deps: []
summary: Pragmatic Engineer x3 and Kent C. Dodds x3 rows; cadence_days 0 / 0.03 for multi-post newsletters
done: "2026-12-30 #31"
---
# Fix registry duplicates and zero cadence

## Goal

Pragmatic Engineer x3 and Kent C. Dodds x3 rows; cadence_days 0 / 0.03 for multi-post newsletters

## Design

Health check 2026-12-08: The Pragmatic Engineer and Kent C. Dodds each have three newsletter rows, and some
newsletters have `cadence_days` of 0 or 0.03 (several issues with the same published time, or multiple lists from
one sender). Merge or mark the duplicates through `sources.py`, and make the cadence ignore same-day duplicates.

## How to Verify

A `sources.py` test covers the cadence fix, and the registry shows one live row per newsletter.
