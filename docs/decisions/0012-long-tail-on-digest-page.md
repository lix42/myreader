# 0012: Publish the long tail with the digest

Date: 2026-12-04 · Status: proposed (first version, open to tuning)

## Context
- Li wants the digest page to become the main tech news source, replacing browsing Feedbin.
- A run scores and clusters every story in the entries window (`all_stories.json`), but only ~26 reach the page.
  Everything else is invisible unless Li opens Feedbin, so a miss in the ranking is never noticed.

## Decision
- `finalize` adds `tail` to `digest.json`: the run's stories that made no section, minus muted stories, stories merged
  into another, stories published in an earlier digest, and anything published before the previous digest date.
- Order: stories Claude classified first, by final score (they keep area, tags, score, summary), then the
  unclassified rest by pre-score, marked "unsorted". Capped at `thresholds.tail_max` (150); `stats.tail_total`
  says how many there were before the cap.
- The page shows it as "Everything else": compact rows, a filter box (`/`), area chips, rank or newest sort,
  60 rows at a time.
- Opens and votes on tail rows use the existing `events.opens` and `votes` docs, so no contract change on the
  feedback side. **Seen is not recorded for tail rows**: scrolling past a list you browse is not a judgment, and it
  would flood the positive-unlabeled negatives (0007).

## Consequences
- An open or 👍 on a tail story is a "the ranking missed this" signal. For classified stories it feeds learned
  interests like any other; unclassified ones have no tags yet, so `interests` ignores them (they still land in
  `feedback.jsonl` with their story id).
- The digest document grows by roughly 30–45 KB, which the run passes through `db_write`. If that proves slow or
  hits a size limit, lower `tail_max` or move the tail to its own `tails/<date>` doc.
- Stories with no publish date can repeat in the next day's tail. Acceptable for now.
