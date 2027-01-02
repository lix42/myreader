---
title: Refresh active feeds just before the digest run
status: done
deps: []
summary: About 1 in 10 posts reach the fetcher after the run Feedbin made; poll active feeds shortly before 8:40 AM PT
done: "2027-01-01 #35"
---
# Refresh active feeds just before the digest run

## Goal

The fetcher has seen what active feeds hold by the time the weekday digest starts, so a post doesn't slip to the next digest.

## Design

Measured 2026-12-30: 74 of 705 matched posts would have slipped, because active feeds are polled every 1 to 12 hours. Shorter intervals alone help little (45 would still slip at a 2 h cap, by a rough simulation). Make active feeds due shortly before 8:40 AM PT on weekdays, in batches the Worker can finish in time (`fetcher.batch` is 40 per 10-minute run).

## How to Verify

`selffetch.py dry-run` stops listing cards that later arrive; the Worker's logs show the active feeds polled between 8:00 and 8:40 AM PT.
