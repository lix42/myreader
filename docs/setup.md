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

The page source is not in this repo; it lives as a claude.ai artifact. Two options for a new account:

- **Keep the existing page** (recommended when the old account stays): share it with the new account with edit
  access. The new account's runs then read and write the same `digests`, `votes` and `events` collections.
- **New page**: copy the page HTML into a new artifact in the new account (ask Claude to read the old artifact
  and publish a copy, declaring the same `db` capability), then seed its database from the local snapshot
  (section 4). Update the link and slug in `RUNBOOK.md`.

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

## 5. The scheduled task

Create it in the Claude app (Scheduled tasks), or ask Claude to create it. Settings used today:

- **Name**: Tech news digest
- **Schedule**: weekdays, 9:45 AM America/Los_Angeles
- **Computer**: the Mac that has the repo, with the `reader` folder connected to the task (otherwise each run
  has to ask for folder access). The Mac must be awake with the Claude desktop app running.
- **Approvals**: runs that need approval stop and wait, so either allow automatic approval for the task or expect
  prompts (folder access, file deletion by git).
- **Prompt** (replace the path and page link):

```
Build today's tech news digest for Li.

The project lives in the connected `reader` folder on Li's Mac (/Users/lix/src/reader, a local git repo named
myreader). Open `RUNBOOK.md` there and follow it step by step. Run every shell step on the Mac with the device
shell, inside that folder. The digest page is the artifact with slug <slug> (<artifact-url>). Read and write its
database (the `votes` and `digests` collections) with the artifact db tools, exactly as the runbook says.

Hard rules:
- Only send GET requests to Feedbin.
- Never print or copy `feedbin.env`.
- Never delete files.
- Never add a git remote or push.
- Don't change code or config unless a step is broken. If you do change something, commit it locally with a
  clear message and mention it.

If the Mac can't be reached, or Feedbin returns 401, stop and report that. Do not publish a partial digest.

Finish with one short message: the page link, the top 3 story titles, and anything that failed or looked off.
```

Once a remote exists, drop or relax the "never add a git remote or push" rule to match.

**First run check**: fire the task once by hand and confirm a `digests/<today>` document appears on the page.

## 6. Running in the cloud instead of the Mac

Possible once the repo has a remote. Differences from the Mac setup:

- **Code**: the run clones the repo at the start of each session (sessions start empty).
- **Credentials**: `FEEDBIN_EMAIL` / `FEEDBIN_PASSWORD` as environment secrets (section 2).
- **Network**: the cloud environment's allowlist must include `api.feedbin.com`, `hn.algolia.com`,
  `news.ycombinator.com`, `lobste.rs`, and the publisher/tracker hosts that `extract` resolves (HEAD/GET).
- **Shell steps**: run with the cloud shell instead of the device shell; the db tools are the same.
- **State (open)**: `data/` (entry window, URL cache, stories log, feedback, learned interests) does not survive
  between cloud sessions. Not decided yet where it should live; see 0008.
