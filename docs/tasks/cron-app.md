---
title: Run the daily digest as a cron app
status: todo
deps: []
priority: low
summary: "Parked spike: GitHub Actions cron + daily.py + Claude API, digest page on a D1-backed Worker (docs/findings/2026-12-08-cron-app-spike.md)"
---
# Run the daily digest as a cron app

## Goal

Replace the claude.ai scheduled prompt with an app that runs on a cron schedule. Li agreed with the plan on
2026-12-08 but parked the work for now.

## Design

See [the spike](../findings/2026-12-08-cron-app-spike.md). In short: `daily.py` runs the RUNBOOK steps on a
GitHub Actions cron. The Claude API, with schema-checked output, handles classify and demo ideas. The digest page
moves to a `web/` Worker on D1 behind Cloudflare Access, because a cron app can't reach the artifact page's db.
It ships as 4 PRs. Open questions for Li are listed at the end of the spike.

## How to Verify

- A manual `workflow_dispatch` run publishes `digests/<today>` to D1 and `state-push` reports changed rows.
- Votes, opens and seen from the new page reach `feedback.jsonl` through `sync-votes`.
- Actions logs show counts and step status only.
- The claude.ai scheduled task is off, and only one runtime publishes.
