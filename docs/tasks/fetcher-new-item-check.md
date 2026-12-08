---
title: Check fetcher new-item counts before cutover
status: done
deps: []
summary: 12-07 logged 79 new items vs ~35-47 on other days; confirm no re-baseline or dedup gap counted old items as new
---
# Check fetcher new-item counts before cutover

## Goal

12-07 logged 79 new items vs ~35-47 on other days; confirm no re-baseline or dedup gap counted old items as new

## Design

Health check 2026-12-08: non-baseline new items per day were 31-47, except 79 on 12-07, the day of two CI deploys.
It may be a Monday peak, or a dedup gap (an item whose guid changed, or a feed whose URL changed and re-fetched as
`fresh` without baseline). Compare 12-07's items by source and by `first_seen_at - published` against other days.

## How to Verify

A query shows how many 12-07 items were published more than 48 h before they were first seen, and the cause is
named (expected peak, or a bug with a test and fix).
