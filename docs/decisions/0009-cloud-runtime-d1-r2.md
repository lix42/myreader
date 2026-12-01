# 0009: Cloud runtime, state in Cloudflare D1, notes in R2

Date: 2026-12-01 · Status: accepted. Supersedes the runtime and repo bullets of 0004 and settles 0008's open question.

## Context
- The weekday run depended on the Mac being awake (0004). Li wants it to run in the cloud with no local machine.
- A cloud session starts from a fresh clone, so `data/` is gone each run (0008, open). Most of `data/` can be
  refetched, but `story_state` (first seen / reported per story) exists nowhere else. Without it every unpublished
  story looks "new today", which breaks New vs Confirmed.
- The artifact page's db was considered and rejected as the system of record: no schema or migrations, reachable
  only through Claude's tools (not from `pipeline.py`), tied to one artifact, unknown limits. More sources are coming
  (social, sites without RSS, the 0005 service), so the state needs a real database.
- `demo-ideas.md` is edited every run, so a cloud run would lose it unless it is stored somewhere.

## Decision
- **Runtime**: a scheduled task that starts a fresh claude.ai cloud session in the `TechDaily` environment
  (repo `lix42/myreader` attached) on weekdays at 9:45 AM America/Los_Angeles. Steps are the same as on the Mac.
- **State**: Cloudflare D1 database `myreader` (ids in `cloud.json`). One table per state file: `kv` (state.json
  minus the local-only Feedbin cursor), `story_state`, `stories`, `feedback`, `interests_learned`, `url_cache`.
  The pipeline still works on local files: `state-pull` at the start of a run, `state-push` after finalize
  (changed rows only, tracked in `data/cloud_base.json`). Schema changes are numbered files in `migrations/`,
  applied with `d1-migrate`.
- **Not stored**: raw Feedbin entries (copyrighted newsletter content). Each run refetches the 10-day window. That
  is ~2 s, which is why the fetch cursor stays local.
- **Notes**: R2 bucket `myreader-notes`, object `demo-ideas.md` (Markdown). Each push first keeps the previous
  version under `history/demo-ideas/<UTC time>.md`. `notes-pull` / `notes-push` move it.
- **Credentials**: claude.ai environment network secrets, injected by the session proxy, so no secret is ever
  inside the container: Basic auth for `api.feedbin.com`, a bearer token (D1 Edit + R2 Edit) for
  `api.cloudflare.com`. The code gets placeholder values (`proxy-injected`). Local runs use
  `CLOUDFLARE_API_TOKEN` or `cloudflare.env` (gitignored) and `feedbin.env` as before.
- **Digest page**: a new page in the cloud account (https://claude.ai/artifact/KASwug8xk5Z9uivqkZsfs7), because the
  old page belongs to the Mac's account and the cloud account cannot open it. Same collections and document shapes;
  seeded from the Mac's db snapshot (3 digests, 15 votes, 3 event docs). The old page is retired.
- **Page db**: delivery and capture only (`digests`, `votes`, `events`). Votes and events keep flowing into D1
  through `sync-votes` + `state-push`.
- **One runtime at a time**: the Mac task is turned off at cutover. Two runtimes would both write
  `digests/<date>` and split the state.

## Consequences
- The Mac is no longer needed. The one-time cutover is in `docs/setup.md` §6.
- The token can reach every D1 database and R2 bucket in the Cloudflare account (Cloudflare API tokens are scoped per
  account for these). The code only addresses the ids in `cloud.json`. A dedicated account would narrow this.
- D1 tables mirror today's files, not a final model for many sources. New sources get new tables or a
  `source` column through migrations, and the 0005 service (likely a Cloudflare Worker) can use the same D1.
- `data/` stays out of git. `demo-ideas.md` was removed from the repo (Li, 2026-12-01); R2 is the only copy.
- D1 was seeded on 2026-12-01 from an export of the Mac's `data/` (state after the 2026-12-01 run: 301 story
  states, 360 scored stories, 63 feedback events, 73 learned tags, 1218 cached links). The Mac is not used after that.
  `state-rebuild` (from the digest page db) remains as a fallback when no `data/` export exists; it cannot recover
  first-seen dates of never-published stories or the link cache.
