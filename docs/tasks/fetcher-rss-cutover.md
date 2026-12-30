---
title: Switch RSS to our fetcher
status: todo
deps: [fetcher-read-path, fetcher-prerun-refresh, registry-activity-from-fetcher]
summary: After a few days of dry runs, set read_from.rss to self, with Li's OK
---
# Switch RSS to our fetcher

## Goal

Read RSS from our fetcher instead of Feedbin, once a few days of dry runs look right and Li agrees.

## Design

Set `read_from.rss` to `self` in `signals.json`. Read the history in `state.json` → `dry_run` first: every lost card needs a known cause. React Native Radio times out on our side; decide whether to fix or drop it. Revert by setting `feedbin` again.

## How to Verify

At least five weekday dry runs with no unexplained lost card, then a digest whose extract line shows the RSS entries read from our fetcher.
