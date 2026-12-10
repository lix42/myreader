# 0017: Summaries from the article itself, written by Haiku

Date: 2026-12-08 · Status: accepted. Builds on 0015 (longer summaries).

## Context
- Until now the summary came from the classify step, which sees only the title and a 600-character snippet
  (0015). Li (2026-12-08): that means trusting other people's words; an agent should read the article.
- The classify step runs in the scheduled claude.ai session. Reading ~100–150 full articles there would crowd its
  context, so a fast, cheap model reads them instead.
- Copyrighted article text must not be stored (the same concern as 0009 and 0012).

## Decision
- New step `reader.py` (RUNBOOK 5a), after `candidates` and before classify. For each candidate it fetches the page
  (GET, text/html only, `skip_url` filters first, 3 MB cap), extracts the post text (`<article>`, else `<main>`, else
  the body without nav, header, footer, aside, scripts) and sends up to 20,000 characters with the title to
  `claude-haiku-5-5` (effort low) using the prompt in `prompts/summarize.md`. Same summary rule as 0015, facts only
  from the article, and `NO_ARTICLE` for paywalls, cookie walls and error pages.
- Output: `data/runs/D/read.json` = `{story_id: {ok, summary?, error?, attempts}}`. Article text stays in memory:
  never on disk, in D1, R2, git or the logs. The step prints counts only.
- Resumable within a ~120 s budget: ids that succeeded or failed for good are skipped on a re-run; network and API
  errors are retried once more.
- `finalize` uses the article summary first (for a merged story, the first id that has one) and the classify summary
  as the fallback. Long-tail stories that were never classified also get the article summary.
- The model call goes through the Anthropic API with no tools, not through Claude Code subagents: text injected into
  a web page can at worst spoil one summary, and never reaches a shell that holds the run's proxy credentials.
- Config in `signals.json` → `reader` (model, workers, budget, caps). The `anthropic` SDK is pinned in
  `requirements.txt`; the rest of the pipeline stays stdlib-only.

## Consequences
- Needs an Anthropic API key in the TechDaily environment as the env var `ANTHROPIC_API_KEY` (docs/setup.md).
  claude.ai network secrets can't be used for `api.anthropic.com`, so the key is readable inside the session: use a
  dedicated key in its own Console workspace with a low monthly spend limit. Workload identity federation would avoid
  a static key, but needs an OIDC token the cloud session doesn't have; it fits a GitHub Actions runner (the parked
  cron spike), whose OIDC token the SDK can exchange. Without a key the step prints "skipped" and the digest keeps
  the classify summaries, so nothing breaks before the key is added.
- Cost: about 150 articles × ~5k tokens a run, roughly $0.10 a day at Haiku 5.5 prices.
- The run now makes one GET per candidate article to publishers' sites (they were only HEAD-resolved before).
- Sites that need JavaScript to render, or block non-browser clients, come back as `no_article` or `http_403`; those
  stories keep the classify summary.
