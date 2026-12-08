# Spike: run the daily digest as a cron app instead of a scheduled Claude prompt

Date: 2026-12-08 · Status: spike, parked. Li read the plan and agreed with it, but chose not to build it yet (2026-12-08).
Task: `cron-app` in `docs/tasks/`.

## Question

Can the weekday digest run as a plain app on a cron schedule, perhaps built on the Claude Agent SDK, instead of a
claude.ai scheduled task whose prompt asks Claude to follow `RUNBOOK.md`? And how would feedback collection and
publishing work without a claude.ai session?

## How it works today

The claude.ai scheduled task "Tech news digest (cloud)" (weekdays at 8:40 AM PT, `docs/setup.md` §5) starts a fresh
Claude Code session in the `TechDaily` environment. Claude orchestrates the run and does two steps by hand:

1. `state-pull` / `notes-pull`: run state from D1, `demo-ideas.md` from R2.
2. `fetch` and `sources.py sync`.
3. Feedback: Claude reads the page's `votes` and `events` collections with the artifact db tools, writes
   `feedback.json`, then runs `sync-votes` and `interests`.
4. `extract`, `sources.py suggest`, `signals`, `releases` and `candidates` (100 candidates at most).
5. **Classify (LLM)**: Claude writes `llm.json` by hand.
6. `finalize` and `state-push`.
7. **Demo ideas (LLM)**: Claude appends to `demo-ideas.md`, then runs `notes-push`.
8. Publish: Claude writes `digest.json` to `digests/<date>` in the page db.
9. Report: the session's last message arrives as a push notification and an email.

The page (`page/digest.html`) records votes, opens and seen in its own db. The session proxy injects the Feedbin and
Cloudflare credentials, so no secret ever enters the container.

## Finding: the page is the blocker, not the LLM

The page's db is reachable only through Claude's artifact tools inside a claude.ai session (0009 already rejected it
as a system of record for this reason). A cron app outside claude.ai can neither publish there nor read feedback back.
Moving off the scheduled prompt therefore takes three changes:

- **Orchestration**: code instead of Claude-follows-the-runbook. Every step except classify and demo ideas is already
  a deterministic CLI call.
- **LLM steps**: Claude API calls with structured output, so `llm.json` is checked against a schema instead of
  written by hand.
- **Delivery and feedback**: a page we host, with `digests`, `votes` and `events` as D1 tables. `sync-votes` reads D1
  directly, and the JSON hand-off in RUNBOOK step 2 goes away.

## Proposed design

- **Runner `daily.py`**: runs the RUNBOOK steps in order as subprocesses, each with a timeout. A fatal step
  (`state-pull`, a Feedbin or Cloudflare 401, `finalize`, `state-push`) exits non-zero, so nothing partial is
  published. A non-fatal step (`sources.py sync`, `suggest`, `releases`, `notes-push`) logs and the run continues.
  The runbook stays the spec.
- **`llm.py`** uses the `anthropic` SDK.
  - Classify sends candidates in batches of about 50. The step-6 rubric moves to `prompts/classify.md`, and the
    existing tag slugs go into the prompt. The output is constrained by a JSON schema (`output_config.format`) and
    then checked in code: every id is present, impact is in 0..1, and `merge_into` points at a real id.
  - Demo ideas: one call that returns new entries as data.
  - Tests use a fake client.
- **Article reading** (Li, 2026-12-08; built separately): after `candidates`, fetch each shortlisted article and have
  Claude Haiku 5.5 read it and write the summary, so summaries come from the post rather than a newsletter blurb.
  - Article text is never stored, only the summary.
  - Shape agreed with that thread: a resumable CLI step that writes `data/runs/<date>/read.json` and prints counts
    only. Classify and finalize prefer its summary.
- **Page Worker `web/`** (separate from the fetcher), on the same D1:
  - A migration adds `digests`, `votes` and `events` with today's shapes, so the contract in `page/README.md` holds.
  - The Worker serves the page and a small JSON API.
  - Cloudflare Access sits in front, with one policy for Li's email. The Worker also verifies the Access JWT.
  - The page swaps `window.claude.use("db")` for a fetch adapter. `onSnapshot` becomes a refetch on focus.
  - `pipeline.py publish` writes the digest to D1.
  - A one-time copy moves the current page db into D1.
- **Schedule**: `.github/workflows/daily.yml`, cron `40 8 * * 1-5` with `timezone: America/Los_Angeles` (GitHub added
  time zones to `schedule` in March 2026), plus `workflow_dispatch`. Scheduled runs can start late under load, so
  8:15 may be safer.
- **Secrets** move to a GitHub environment `daily`: `FEEDBIN_EMAIL`, `FEEDBIN_PASSWORD`, `CLOUDFLARE_API_TOKEN`
  (D1 + R2) and `ANTHROPIC_API_KEY`. The job runs only from `main`, never on pull requests.
- **Public logs**: the repo is public, so Actions logs are public too. The runner prints counts and step status only:
  no titles, summaries, URLs or feedback, and no uploaded artifacts.
- **Report**: GitHub emails a failed run. A successful run needs no message because the page is the report. A Worker
  could send a top-3 email later.

## Options considered

| Choice | Option | Verdict |
| --- | --- | --- |
| How Claude is called | Claude API with structured output | Recommended. A fixed pipeline with two judgment steps (three with article reading); cheaper, faster and testable. |
| How Claude is called | Claude Agent SDK following `RUNBOOK.md` | Closest to today, but an LLM keeps choosing the next shell step. Better kept for a later read-only "diagnose a failed run" step. |
| How Claude is called | Managed Agents scheduled deployment | Hosted loop and cron, but in beta, bills session runtime on top of tokens, and still needs the page moved. |
| Where it runs | GitHub Actions cron | Recommended. Free for a public repo, has the open network `extract` needs, and CI already lives there. |
| Where it runs | Cloudflare Worker cron | No Python, and a Worker's CPU limits are too tight. Would need Containers. |
| Where it runs | Li's Mac | Brings back "the Mac must be awake", which 0009 removed. |
| Page and feedback | Worker on D1 behind Access | Recommended. Feedback lands in the D1 database the pipeline already uses. |
| Page and feedback | Keep the claude.ai artifact | Not reachable from a cron app. |
| Billing | Anthropic API key | Recommended; the documented route for SDK apps. |
| Billing | Subscription token (`claude setup-token`) | Agent SDK only, and Anthropic's docs steer SDK apps to API keys. |

## Cost (estimates)

| Item | Per run |
| --- | --- |
| Classify on Claude Opus 5.5 ($4 / $20 per M tokens): about 30K input + 15K output and thinking | about $0.45 |
| Demo ideas | about $0.05 |
| Article reading on Claude Haiku 5.5 ($0.10 / $0.50 per M tokens): about 100 articles × 5K tokens | about $0.05 |

That comes to about $12 a month for about 22 weekday runs, or about half that with Sonnet 5.5 for classify. GitHub
Actions is free for a public repo. Workers Paid already covers the Worker and D1, and Access is free for up to 50
users. Today's run uses Li's Claude subscription instead.

## Rollout, if built

Each PR is safe to merge on its own. The claude.ai task keeps running until cutover, and only one runtime publishes
at a time (0009).

1. **Page on D1**: the migration, the `web/` Worker, the page adapter, `publish`, and `sync-votes` from D1.
   Publish to both pages and read feedback from both for a few days. Li applies the migration and sets up Access once.
2. **LLM steps in code**: `llm.py`, the prompts and the schema. Compare one run against a hand-written `llm.json`.
3. **Runner and workflow**: started only by hand at first.
4. **Cutover**: turn off the claude.ai task, enable the cron, retire the artifact page, and update RUNBOOK,
   setup.md and CLAUDE.md. Then write a decision record.

## Open questions for Li

- A custom domain for the page needs a Cloudflare zone; otherwise it gets a `workers.dev` address.
- Is a failure-only email enough, or should the daily top-3 email come back?
- Which model should classify use: Opus 5.5 or Sonnet 5.5?

## Sources

- [GitHub Actions: late March 2026 updates](https://github.blog/changelog/2026-03-26-github-actions-late-march-2026-updates) (time zones for `schedule`)
- [Claude Agent SDK docs](https://docs.claude.com/en/api/agent-sdk) (authentication)
- Plan doc: https://claude.ai/artifact/9jPWyTM9NbDfuDk1W3SSGs
