# 0010: Keep the digest page source in the repo

Date: 2026-12-01 · Status: accepted. Reverses the "page source is not kept in this repo" rule (CLAUDE.md, 0008 era).

## Context
- The page was rebuilt in the cloud account (0009), and Li wants to keep improving it.
- With the source only inside the artifact, every change starts by reading the live page back, there is no history,
  and a mistaken publish has no diff to review.

## Decision
- `page/digest.html` is the source of the digest page. `page/README.md` holds the publish steps and the data
  contract between the page and `pipeline.py` (`digests`, `votes`, `events`).
- Changes are made in the file, published to the same artifact URL, and committed together.
- The page holds no secrets or personal data. Digests, votes and events stay in the page's database, not in git.

## Consequences
- Page changes are reviewable and reversible through git.
- The live page can still drift if someone edits it elsewhere; the publish step reads it first and merges.
