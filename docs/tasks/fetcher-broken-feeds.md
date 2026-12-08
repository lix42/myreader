---
title: Fix the five feeds the fetcher never reached
status: todo
deps: []
priority: low
summary: GitHub Engineering 404, Polygon 404, egghead 403, React Native Radio timeout, HugoGiraudel over 4 MB cap
---
# Fix the five feeds the fetcher never reached

## Goal

GitHub Engineering 404, Polygon 404, egghead 403, React Native Radio timeout, HugoGiraudel over 4 MB cap

## Design

Found by the 2026-12-08 health check: these five sources have failed every fetch since the Worker went live. Find
the moved feed URLs (GitHub Engineering, Polygon) and update them with `sources.py`; decide with Li whether egghead
(members-only) and React Native Radio stay; for HugoGiraudel either raise `fetcher.max_bytes` or drop the source.

## How to Verify

`selffetch.py status` lists none of the five under "failing 3+ times in a row".
