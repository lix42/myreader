# Setting up the routine (new machine, new account, or cloud)

How to stand up the weekday digest from scratch: the scheduled task, the digest page and its database, and the
Feedbin credentials. Decisions behind this: [0004](decisions/0004-delivery-and-runtime.md),
[0008](decisions/0008-portable-setup.md).

## 1. Get the repo

```
git clone <remote> ~/src/reader      # once a remote exists; until then copy the folder
```

`data/` is gitignored (newsletter content and reading history). To keep learned interests and history, copy
`data/` from the old setup as well, or at least `data/db/snapshot.json` (see section 4).

## 2. Feedbin credentials

`feedbin_fetch.py` reads, in order:

1. Environment variables `FEEDBIN_EMAIL` and `FEEDBIN_PASSWORD` (use this for cloud runs: store them as secrets
   of the cloud environment, never in the repo or the task prompt).
2. `feedbin.env` next to the script (local runs): two lines `FEEDBIN_EMAIL=...` and `FEEDBIN_PASSWORD=...`,
   `chmod 600`. It is gitignored.

If neither is set, the fetch stops with "Feedbin credentials missing". Never print or copy either source.

## 3. The digest page

The page source is `page/digest.html` (0010); the live page is a claude.ai artifact with a `db` capability. Two
options for a new account:

- **Keep the existing page**: share it with the new account with edit access. The new account's runs then read and
  write the same `digests`, `votes` and `events` collections.
- **New page**: publish `page/digest.html` as a new artifact in the new account with
  `capabilities: {"db": {"rules": [{"path": "", "read": "view", "write": "owner"}]}}`, then seed its database from the
  local snapshot (section 4). Update the link in `RUNBOOK.md`, `page/README.md` and the scheduled task's prompt.

## 4. Local copy of the online database

`data/db/snapshot.json` is a manual, one-way copy of the page's database. It is never synced automatically.

**Pull (online → local).** Ask Claude: *"Pull the digest page db into the local snapshot (docs/setup.md §4)."*
Claude does:

1. `ArtifactData list` each of `digests`, `votes`, `events` with `limit: 1000` (page with `cursor` if a result
   has `next_cursor`) and `out_dir` set to a scratch dir. That writes `<dir>/<collection>/<doc_id>.json`.
2. Bundle the dir into one file `{"collections": {name: [{"id", "data"}]}}` and put it at
   `data/db/incoming.json` (in a cloud run the dir can be passed directly instead).
3. `python3 pipeline.py db-import data/db/incoming.json <artifact-url>` → `data/db/snapshot.json`. The previous
   snapshot is kept as `data/db/snapshot.prev.json`.

**Seed (local → new, empty page).**

1. `python3 pipeline.py db-seed` → `data/db/seed/batch-NNN.json` (up to 50 writes each) plus one JSON file per
   document under `data/db/seed/docs/<collection>/`.
2. For each batch file, Claude calls `ArtifactData batch` on the new page with those entries, turning each
   `doc_path` into `file_path` (stage the doc files first when the repo is on the Mac).
3. Only seed an empty database: `set` without `if_version` is refused for documents that already exist.

## 5. Cloud setup (current, 0009)

Everything below exists already for Li's account. This section is how to recreate it.

**Cloudflare** (account id in `cloud.json`):
- D1 database `myreader`, schema from `migrations/` (`python3 pipeline.py d1-migrate`). `0002_sources.sql` adds the
  source registry (0011); `python3 sources.py sync` fills it from Feedbin.
- `0004_demo_ideas.sql` adds the FE demo ideas table (0018).
- R2 bucket `myreader-notes`, object `demo-ideas.md`: the demo-ideas backlog before 0018, kept as an archive. Old
  versions are under `history/demo-ideas/`.
- An API token (custom token, this account only) with **Account → D1 → Edit** and
  **Account → Workers R2 Storage → Edit**. New ids go in `cloud.json`.

**claude.ai cloud environment** `TechDaily` (personal):
- Repository `lix42/myreader` attached. Network: unrestricted, because `extract` resolves links on any publisher host.
- Network secrets (entered in the secure form, never in chat or files): `api.feedbin.com` with Basic auth (Feedbin
  email and password) and `api.cloudflare.com` with a Bearer token. The proxy injects them, so no secret is inside
  the container.
- Environment variables (not secrets): `FEEDBIN_EMAIL=proxy-injected`, `FEEDBIN_PASSWORD=proxy-injected`
  (placeholders the proxy overwrites), `TZ=America/Los_Angeles`.
- For `reader.py` (0017, 0019): `MYREADER_ANTHROPIC_API_KEY` as an environment variable holding a real key. Not
  `ANTHROPIC_API_KEY`: cloud sessions reserve that name for Claude Code and the shell sees it empty. Network secrets can't be
  set for `api.anthropic.com`, so this one is visible inside the session: use a dedicated key in its own Console
  workspace with a low spend limit.
- No setup script: the pipeline is stdlib Python 3.10+. Only `reader.py` needs a package; the run installs
  `requirements.txt` itself (RUNBOOK step 5a), and without it or the key the step skips.

**Scheduled task** "Tech news digest (cloud)" (created 2026-12-01, id `trig_012WAiUavScHKWD8qDxgKQ5D`, no
connectors needed): fresh session per run in `TechDaily`, cron
`CRON_TZ=America/Los_Angeles 40 8 * * 1-5` (Li asked for 9 AM; it starts 8:40 so the digest is ready by 9, off the
busy top of the hour; the fetcher refreshes its feeds from 8:00, so if this moves, move `fetcher.prerun.start` in
`signals.json` too, 0027), push notification and email on finish (the email carries the run's
closing summary: page link, top 3 titles, problems). The email setting can only be set when the task is created.
The email goes to the claude.ai account's address; a Gmail filter there forwards it to lix@xuli.dev (Li, 2026-12-01).
Prompt:

```
Build today's tech news digest for Li.

You are in a fresh cloud session (environment TechDaily) with the lix42/myreader repo checked out. If cloud.json is
missing from the checkout, the cloud code isn't merged into main yet: run
`git fetch origin claude/quirky-edison-seqxyf && git checkout claude/quirky-edison-seqxyf` first.

Read CLAUDE.md, then open RUNBOOK.md and follow it step by step, starting at step 0 (state-pull). Run
shell steps in the repo checkout. The digest page is https://claude.ai/artifact/KASwug8xk5Z9uivqkZsfs7. Read and
write its database (digests, votes, events) with the ArtifactData tool, exactly as the runbook says.

Hard rules:
- Only send GET requests to Feedbin.
- Never print credentials or environment variable values.
- Touch only the Cloudflare D1 database and R2 bucket named in cloud.json. Never delete rows or objects.
- Never delete files. Don't push to main.
- Don't change code or config unless a step is broken. If you do, push it to a new claude/ branch and say so.

If state-pull fails, Feedbin or Cloudflare returns 401, or state-push fails, stop and report it. Do not publish a
partial digest.

Finish with one short message: the page link, the top 3 story titles, and anything that failed or looked off.
```

**First run check**: fire the task once by hand and confirm a `digests/<today>` document appears on the page and
`state-push` reported changed rows.

## 6. Cutover from the Mac (one time)

Only one runtime may be active. Done on 2026-12-01 from a zip of the Mac's `data/`: unpack it into `data/` of a
fresh checkout (state files only), `python3 pipeline.py state-push`, then verify with `state-pull` into a clean copy.

Without a `data/` export:

1. Turn off the Mac "Tech news digest" scheduled task in the Claude desktop app.
2. Pull the page db into a scratch dir: `ArtifactData list` of `digests`, `votes` and `events` (`limit: 1000`,
   `out_dir` = the dir).
3. `python3 pipeline.py state-rebuild <dir>`: rebuilds `stories.jsonl`, `story_state.json` and `state.json` from the
   published digests, then `sync-votes` and `interests` with the same votes/events. Refuses to overwrite existing
   local state.
4. `python3 pipeline.py state-push` seeds D1.
5. Create or enable the cloud scheduled task (§5) and fire it once.

What does not come back without the Mac: first-seen dates of stories that were never published (so early runs may
label more stories as new) and the link cache (rebuilt by `extract`).
