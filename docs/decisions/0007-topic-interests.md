# 0007: Topic interests and implicit feedback

Date: 2026-11-25 · Status: accepted (v0)

## Context
- Interest is about entities, not event types. A Solid major release matters a lot, an Astro release much less,
  and an Angular release is negative.
- Li rarely presses 👎 and doesn't open stories he doesn't care about. Missing votes mean both "fine, not exciting"
  and "didn't read". The data is positive-unlabeled.

## Decision
- **Tags**: the classify step adds 2–5 tags per story: entities first, then topics. The story's area is the
  implicit last level.
- **Stated interests**: `interests.json` (committed, edited by Li) holds values in [-1, 1]. It is seeded from Li's
  own words: `solid +1`, `astro +0.1`, `angular -1`. Stated values always win over learned ones.
- **Learned interests**: `pipeline.py interests` → `data/interests_learned.json`. Per-story label: the latest
  non-zero vote (±3), else opened (+1), else seen without opening (-0.5), else unlabeled (ignored). Per tag:
  `clip(sum / 3 / (n + 2), -1, 1)`, which shrinks values toward 0 when there is little data. Lookup order: the most
  specific stated tag, then the strongest learned tag, then the area at half weight once it has 5 or more labeled stories.
- **Ranking**: `score × (1 + 0.4 × interest)`. Interest re-ranks stories, and importance (0003) still gates them.
  **Mute**: interest ≤ -0.8 hides a story unless impact ≥ 0.85. Hidden stories are listed in a collapsed
  "hidden by your interests" line on the page, so nothing disappears without a trace.
- **Implicit feedback on the page**: link opens (story and HN link) and "seen" (≥ 60% visible for ≥ 1 s) are written
  to one `events/<date>` document per digest, with debounced writes. They are synced to `data/feedback.jsonl` as
  `kind: open | seen` events, recorded once per story.

## Caveats
- Position bias: top stories are seen and opened more. Only "seen" stories count as negatives. Position can be
  modeled later.
- Opens outside the page (Feedbin, the newsletter itself) are invisible, so skipped stories are a weaker signal
  than they look.
- Learned values from a handful of votes are noisy. They are deliberately damped.
