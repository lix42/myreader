# 0008: Portable setup (env credentials, local db snapshot)

Date: 2026-12-01 · Status: accepted (cloud-state question settled by [0009](0009-cloud-runtime-d1-r2.md))

## Context
- Li wants to be able to move the routine to another Claude account, and possibly run it in the cloud instead of
  on the Mac (0004 assumed Mac-only, local git, credentials in a file).
- The digest page's database (`digests`, `votes`, `events`) lives with the artifact in this account. Li is fine
  with that, but wants a local copy and a way to seed a new setup from it.

## Decision
- **Credentials**: `feedbin_fetch.py` reads `FEEDBIN_EMAIL` / `FEEDBIN_PASSWORD` from the environment first,
  then falls back to `feedbin.env`. Neither is ever printed.
- **Local db copy**: `data/db/snapshot.json`, a one-way, manual pull of the whole online db
  (`pipeline.py db-import`). No automatic sync. The previous snapshot is kept as `snapshot.prev.json`.
- **Seeding**: `pipeline.py db-seed` turns the snapshot into ArtifactData batch files (`data/db/seed/`) for a new,
  empty page. The pipeline itself never talks to the artifact; Claude moves the data with the db tools.
- **Git remote**: allowed in principle (Li, 2026-12-01). 0004's "no remote" stays in force until one is added.

## Consequences
- The snapshot is under `data/`, so it is gitignored like the rest of Li's reading history; moving it to a new
  setup is a file copy.
- Procedures are in `docs/setup.md`.
- **Open**: cloud runs start without `data/`. Options: rebuild state from the online db each run, a private
  storage location for `data/`, or committing a minimal state subset. Decide before switching to cloud.
