# 0018: FE demo ideas as a D1 table, shown on the digest page

Date: 2026-12-10 · Status: accepted. Supersedes the demo-ideas note of 0009 (R2 `demo-ideas.md`).

## Context
- The weekday run collects web APIs and platform features that could become a small live demo (RUNBOOK 7b). Until
  now it appended them to `demo-ideas.md` in R2 (0009), which Li never sees: the only copy is in a bucket.
- Li (2026-12-10) asked for a table of the FE demo ideas, set up and seeded with the ideas collected so far.
- An idea has the same few fields every time (feature, source, digest date, story, why, demo angle, status), and a
  status that changes later (idea → planned → built, or dropped). That fits rows better than a Markdown file that the
  run edits by hand.

## Decision
- **Store**: D1 table `demo_ideas` (`migrations/0004_demo_ideas.sql`), one row per idea, keyed by the canonical
  source URL (`idea_id` = `i_` + sha1 of it). Rows are never deleted; a dropped idea gets status `dropped`.
- **Writer**: `ideas.py` only. `add FILE` takes the run's new ideas as JSON and skips URLs already in the table
  (insert-only, so a re-run or a repeat never resets a status). `status` changes an idea's status when Li asks.
  `import-md` backfilled the old Markdown backlog (11 ideas, 2026-11-30 .. 2026-12-10) and stays for a re-import.
- **View**: the digest page gets an "Ideas" view (`#ideas`): a table of date, idea (feature, demo angle, why, source)
  and status, with status filters. It reads the doc `demo_ideas/all` = `{updated_at, ideas: [...]}` from the page db,
  which the run writes after the digest (RUNBOOK 8), from `data/demo_ideas.json` that `ideas.py` exports. The page
  never reads D1, as for the digests (0009).
- `demo-ideas.md` stays in R2 as an archive. `notes-pull` / `notes-push` remain for other notes.

## Consequences
- Li sees the backlog next to the digest, newest first, and can ask Claude to mark ideas planned, built or dropped.
- The run has one more publish (`demo_ideas/all`, a few KB). If it fails, the table in D1 is still right and the
  next run's publish catches the page up.
- One more D1 writer to keep in CLAUDE.md's list.
