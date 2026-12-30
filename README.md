# myreader

A small news routine that finds and summarizes important tech news, frontend first but not only. It learns what
Li cares about from feedback, and is meant to grow its sources (authors, publications) and channels (RSS,
newsletters, social) beyond the starting point.

**Status: v0.** Feedbin (RSS + newsletters) plus Hacker News and Lobsters are the inputs. A weekday scheduled Claude
task runs the pipeline in a claude.ai cloud session and publishes the digest to a claude.ai artifact page with
per-story 👍/👎. Run state and the FE demo-ideas table live in Cloudflare D1 (0009, 0018), so no local machine is needed. The digest
page shows the demo ideas as a table under "Ideas".

## How a run works

```
Feedbin delta ─┐
               ├─> extract (newsletter links, tracker decode/resolve) ─> stories (cluster by canonical URL)
HN / Lobsters ─┘                                                              │
                     Claude classifies: area, impact, tags, summary, merges ◄─┘
                                          │
          score = impact-gated(corroboration, primary source, attention) × interest
                                          │
                 digest → artifact page db ──► votes / opens / seen ──► data/feedback.jsonl ──► learned interests
```

The step-by-step procedure is in [`RUNBOOK.md`](RUNBOOK.md). The reasoning is in [`docs/decisions/`](docs/decisions/).

## Layout

| Path | What |
| --- | --- |
| `pipeline.py` | The pipeline: `fetch`, `extract`, `signals`, `releases`, `candidates`, `finalize`, `sync-votes`, `interests`, `db-import`, `db-seed` |
| `feedbin_fetch.py` | Read-only Feedbin v2 client (GET only); also used for one-off exploration pulls |
| `reader.py` | Reads each candidate's article and has Haiku write its summary (0017); article text is never stored |
| `prompts/` | Model prompts (`summarize.md` for `reader.py`) |
| `sources.py` | Source registry in D1 (0011): `sync`, `suggest`, `status` (`status prune` lists unsubscribe candidates, 0013), `lookup`, `add` (the one Feedbin write), `add-newsletter`, `dismiss`, `follows` (the page's Follow clicks → our fetcher, 0024), `unfollow` |
| `.claude/skills/follow-source/` | Skill: follow an RSS feed or newsletter Li names, end to end |
| `fetcher/` | Self-hosted fetcher (0012): Cloudflare Worker polling the registry's RSS feeds and the watchlist's releases (0022) into D1. Redeploys from CI on merge to `main` (0014) |
| `selffetch.py` | Read-only views of the fetcher's D1 tables: `status`, `compare` (vs Feedbin). `pull` hands its entries to `extract`, `dry-run` checks a digest that reads from it (0023) |
| `cloudstore.py` | Cloudflare D1 (run state) and R2 (Markdown notes) client, stdlib only (0009) |
| `cloud.json` | Cloudflare account, D1 database and R2 bucket ids (not secrets) |
| `migrations/` | D1 schema, numbered SQL files applied by `pipeline.py d1-migrate` |
| `analyze.py` | Exploratory stats over `cache/` |
| `tiers.json` | Source tiers (t1 frontend, t2 eng/AI, t3 keyword-gated, ignore) and the t3 keyword gate |
| `signals.json` | Publisher groups, primary-source domains, link filters, thresholds, source-registry settings |
| `watchlist.json` | GitHub repos whose stable releases become channel items (0013); the fetcher reads them (0022) |
| `interests.json` | Stated interests (`-1` mute … `+1` strong), edited by hand |
| `RUNBOOK.md` | What the scheduled run does, step by step |
| `docs/setup.md` | Setting up the routine: scheduled task, new account, cloud, db snapshot and seeding |
| `page/` | Digest page source and its data contract with the pipeline (0010) |
| `docs/decisions/` | Decision records (0001–0026) |
| `docs/findings/` | Dated write-ups from exploration and parked spikes |
| `docs/TASKS.md`, `docs/tasks/` | To-dos, kept with the `tasks` CLI (`TASKS.md` is generated) |
| `tests/` | Python unit tests (pytest); config in `pyproject.toml`, tool pins in `requirements-dev.txt` |
| `.github/workflows/ci.yml` | CI: mypy + pytest, and the fetcher's `tsc` + vitest, on PRs and pushes to `main` |
| `.github/workflows/deploy-fetcher.yml` | Redeploys the fetcher Worker when `fetcher/` or `watchlist.json` changes on `main` (0014) |
| `data/` *(gitignored)* | Rolling entries window, URL cache, stories log, feedback events, learned interests, per-run outputs |
| `cache/` *(gitignored)* | Raw exploration pulls |
| `feedbin.env`, `cloudflare.env` *(gitignored)* | Local-run credentials (or env vars, see below). Cloud runs use environment network secrets |

## Running by hand

```
python3 pipeline.py state-pull     # restore run state from D1
python3 pipeline.py fetch
python3 sources.py sync            # Feedbin subscriptions -> source registry (D1), data/sources.json
python3 selffetch.py pull          # our fetcher's entries, after sources.py sync (0023)
python3 pipeline.py extract        # repeat while it says "re-run extract"
python3 sources.py suggest         # feeds for liked stories' sites we don't follow
python3 pipeline.py signals
python3 pipeline.py releases      # GitHub releases watchlist, from the fetcher's D1 rows (0013, 0022)
python3 pipeline.py candidates     # → data/runs/<date>/candidates.json
# write data/runs/<date>/llm.json (classification; see RUNBOOK step 6)
python3 pipeline.py finalize       # → data/runs/<date>/digest.json
python3 pipeline.py state-push     # save changed state rows to D1
python3 ideas.py add data/runs/<date>/ideas.json   # new FE demo ideas -> D1 demo_ideas (RUNBOOK 7b, 0018)
```

Requires Python 3.10+, stdlib only, except `reader.py` (`pip install -r requirements.txt`, `MYREADER_ANTHROPIC_API_KEY`, 0019). Credentials: `FEEDBIN_EMAIL` and `FEEDBIN_PASSWORD` environment variables, or `feedbin.env` with the same keys; `CLOUDFLARE_API_TOKEN` or `cloudflare.env` for D1/R2 (cloud runs get both from environment network secrets)
(mode 600). Environment variables win.

## Tests and CI

```
pip install -r requirements-dev.txt   # pytest, mypy and requirements.txt; the rest of the pipeline is stdlib-only
mypy                                  # type check (settings in pyproject.toml)
pytest                                # unit tests in tests/
cd fetcher && npm ci && npm run typecheck && npm test
```

Tests never touch the network, Feedbin, D1 or R2, and don't read `data/`. Config-dependent tests patch the values
they need (see `tests/conftest.py`), so retuning `signals.json` or `tiers.json` doesn't break them. GitHub Actions
runs all of the above on every pull request and on pushes to `main`, on Python 3.10 and 3.13.

## Sources

Every RSS feed and newsletter we collect is a row in the D1 `sources` table (0011), with its status (active, slow,
dormant, dead, pending) and how often it posts. To follow something new, ask Claude ("follow https://...") and the
`follow-source` skill checks whether it is tracked, finds the feed, subscribes it in Feedbin and registers it.
`python3 sources.py status` summarizes the registry. The digest shows how each story reached us and whether its site
is followed, and lists feeds for sites behind stories Li liked. The Follow button there registers the feed for our own fetcher only, at
the next weekday run (0024).

## Outside the repo

- The digest page is a claude.ai artifact (link in `RUNBOOK.md`). Its source is `page/digest.html` (0010); its
  database holds the `digests`, `votes`, `events`, `follows` and `demo_ideas` collections.
- The weekday scheduled task ("Tech news digest (cloud)", 8:40 AM PT, ready by 9) follows `RUNBOOK.md`. How to recreate it, and how
  to copy the page db locally or seed a new page: [`docs/setup.md`](docs/setup.md).
