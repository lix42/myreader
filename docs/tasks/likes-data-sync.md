---
title: Copy likes, quotes and notes to the site's database
status: todo
deps: []
summary: annotations table in myreader, a separate myreader-likes D1, and a run step that keeps it in step (0026)
---
# Copy likes, quotes and notes to the site's database

## Goal

After each run, `myreader-likes` holds exactly the stories Li likes and hasn't kept off the site, with their quotes and notes.

## Design

- Migration for `annotations` in `myreader`. A second migrations folder for `myreader-likes`: `likes` (story id, digest date, title, url, site, quote, note), `like_tags`, and an FTS5 index over title, site, tags, quote and note.
- The run reads the page's `annotations` collection with votes and events (RUNBOOK step 2) and stores the latest version per story.
- A new step compares the wanted set (latest vote 1, not hidden) with `myreader-likes`, then adds, updates and removes rows. Safe to repeat.
- Title, tags and site are copied when a story is first published and not changed later. A story without tags uses its area. Digests supply the fields for stories already liked (68 on 2026-12-30, 1 of them missing from every digest).
- `cloudstore.py` addresses one database today; let it take the second id from `cloud.json`. Update the Cloudflare rule in `CLAUDE.md` in the same PR.

Creating the database and applying migrations need Li's go-ahead.

## How to Verify

pytest covers add, edit, un-like, hide, re-like and a repeated run, with no network. After a real run, the row count matches the number of current likes minus hidden ones.
