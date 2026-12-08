# 0015: Longer story summaries

Date: 2026-12-08 · Status: accepted. Changes the summary rule in `RUNBOOK.md` step 6 and `CLAUDE.md`.

## Context
- Li asked (2026-12-08) for longer post summaries, to tell from the digest whether a post is worth opening.
- Summaries were 1–2 sentences, and only for stories with impact ≥ 0.4 or HN ≥ 300, so many cards (and most of the
  long tail, 0012) had a title only.
- Summaries may only use facts from the title and snippets. Snippets were capped at 300 characters and, for RSS
  posts, came from Feedbin's `summary` field, a short excerpt. That is too little material for a longer summary
  without inventing details.

## Decision
- Summary: 2–3 sentences, about 40–70 words. Substance first (what shipped or changed, the key claim, the specifics
  the snippets give), then why it matters or who should read it. No restating the title; shorter when snippets are thin.
- Written for every candidate with impact ≥ 0.2 or HN ≥ 300 (sponsors, jobs and off-topic posts still get none).
- Snippets: up to `thresholds.snippet_chars` (600) characters. For RSS posts and essay newsletters the opening of the
  entry's content is used when it is longer than Feedbin's summary. Step 5 prints all snippets, not just the first.
- The page clamps long-tail summaries to 3 lines instead of 2. Main cards are not clamped.

## Consequences
- The classify step writes more text (roughly 60–100 summaries a run instead of about 25).
- Snippets stay in local `data/` only; nothing new reaches D1 or R2. The fetcher Worker (0012) still stores 300-char
  snippets; raise its `snippet_chars` at cutover if summaries from its items come out thinner.
- The rule lives in the runbook prompt and `signals.json`, so it carries over if report generation moves to an app.
- Applies from the next run; digests Li has already seen are not republished.
