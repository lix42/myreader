# myreader

A small news routine that finds and summarizes important tech news, frontend first but not only. It learns what
Li cares about from feedback, and is meant to grow its sources (authors, publications) and channels (RSS,
newsletters, social) beyond the starting point.

**Status: v0.** Feedbin (RSS + newsletters) plus Hacker News and Lobsters are the inputs. A weekday scheduled Claude
task runs the pipeline on this Mac and publishes the digest to a claude.ai artifact page with per-story 👍/👎.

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
| `pipeline.py` | The pipeline: `fetch`, `extract`, `signals`, `candidates`, `finalize`, `sync-votes`, `interests`, `db-import`, `db-seed` |
| `feedbin_fetch.py` | Read-only Feedbin v2 client (GET only); also used for one-off exploration pulls |
| `analyze.py` | Exploratory stats over `cache/` |
| `tiers.json` | Source tiers (t1 frontend, t2 eng/AI, t3 keyword-gated, ignore) and the t3 keyword gate |
| `signals.json` | Publisher groups, primary-source domains, link filters, thresholds |
| `interests.json` | Stated interests (`-1` mute … `+1` strong), edited by hand |
| `RUNBOOK.md` | What the scheduled run does, step by step |
| `docs/setup.md` | Setting up the routine: scheduled task, new account, cloud, db snapshot and seeding |
| `docs/decisions/` | Decision records (0001–0008) |
| `docs/findings/` | Dated write-ups from exploration |
| `data/` *(gitignored)* | Rolling entries window, URL cache, stories log, feedback events, learned interests, per-run outputs |
| `cache/` *(gitignored)* | Raw exploration pulls |
| `feedbin.env` *(gitignored)* | Feedbin credentials (or env vars, see below) |

## Running by hand

```
python3 pipeline.py fetch
python3 pipeline.py extract        # repeat while it says "re-run extract"
python3 pipeline.py signals
python3 pipeline.py candidates     # → data/runs/<date>/candidates.json
# write data/runs/<date>/llm.json (classification; see RUNBOOK step 6)
python3 pipeline.py finalize       # → data/runs/<date>/digest.json
```

Requires Python 3.10+, stdlib only. Credentials: `FEEDBIN_EMAIL` and `FEEDBIN_PASSWORD` environment variables, or `feedbin.env` with the same keys
(mode 600). Environment variables win.

## Outside the repo

- The digest page is a claude.ai artifact (link in `RUNBOOK.md`). Its source is not kept here; it holds the
  `digests`, `votes` and `events` collections.
- The weekday scheduled task ("Tech news digest", 9:45 AM PT) follows `RUNBOOK.md`. How to recreate it, and how
  to copy the page db locally or seed a new page: [`docs/setup.md`](docs/setup.md).
