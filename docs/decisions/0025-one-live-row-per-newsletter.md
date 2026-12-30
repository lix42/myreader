# 0025: One live registry row per newsletter

Date: 2026-12-30 · Status: proposed. Narrows 0011's "one row per channel" for newsletters.

## Context
- Feedbin makes one subscription per sender address, so one newsletter can hold several rows. The Pragmatic Engineer has
  four live ones (essays, The Pulse, the podcast and announcements, each a Substack section), Kent C. Dodds three (one
  per site). During the 0016 pilot, newsletters that also reach our own address have a Feedbin row and a self row.
- These rows aren't redundant: they carry different issues. Dropping one would lose content.
- Many newsletters are delivered twice, seconds to an hour apart. The median gap between "entries" was then 0 to 0.04
  days for weekly newsletters.

## Decision
- **New status `merged`.** At the end of `sources.py sync`, live newsletter rows with the same title are one newsletter:
  the most active, then oldest, row keeps its status, the others become `merged`. Dormant and dead rows keep theirs.
  Mail from the platform itself ("Substack") is excluded, since unrelated lists share that name. RSS rows are never
  merged: the fetcher polls by status.
- **`merged` only affects the registry's bookkeeping.** Entries are still collected with their tier, the origin counts
  as followed, and sign-up confirmations still match. `status prune` leaves these rows out. Each sync recomputes the
  status, so a merged row takes over when the kept one goes quiet or is unsubscribed.
- **Cadence counts issues.** Newsletter emails within 12 hours of each other are one issue, for `cadence_days` and
  `entries_90d`. RSS feeds keep every entry, because fast feeds really do post hourly. A cadence that rounds to 0 is
  stored as null for any kind; the fetcher already treated the two alike.

## Consequences
- No migration: `status` is free text. The first sync marks the rows, and cadences correct themselves at each row's weekly
  activity check.
- Grouping is by title, so two newsletters with the same sender name would merge. That costs nothing but a status.
- The kept row's cadence describes its own list, not the whole newsletter.
