# 0013: Coverage beyond frontend: GitHub releases watchlist, primary feeds, pruning

Date: 2026-12-04 · Status: proposed (first version, guesses marked); the feeds are read through the fetcher since 0022. Builds on 0003 (sparse areas) and 0011 (registry).

## Context
- 0003: frontend has about 15 newsletters, while AI, Rust, mobile and security have 1–2 or none. Outside frontend,
  stories reach the digest mostly through HN and Lobsters, and "Outside frontend" was capped at 8.
- 0003 planned a GitHub releases watchlist; it was never built.
- 0011's first sync found 282 of 499 subscriptions dead. Pruning was left as Li's call.

## Decision
- **Releases step** (`pipeline.py releases`, after `signals`): for each repo in `watchlist.json`, read
  `github.com/<owner>/<repo>/releases.atom` (GET, no token, no API rate limit) and keep releases from the last
  `window_days` (4, so Monday sees the weekend) that are stable and at or above the repo's `level`
  (`major` | `minor` default | `all`), optionally filtered by a `tag` regex for monorepos. Pre-releases are dropped
  by tag (`rc`, `beta`, `canary`, `next`, ...). On 0.x, a minor bump counts as major.
- A release is a **channel item** (`kind: github`, publisher `github`), like HN and Lobsters: it never counts as
  an independent publisher. Its URL already matches `primary_path_patterns`, so it gets the primary-source point,
  and newsletters that link the same release corroborate it. Up to 20 releases go to the classifier as extra
  candidates every run, so they don't lose the pre-score race against well-covered frontend links. Area and impact
  still come from the classify step, so a routine minor release scores low.
- **Feeds**: `docs/findings/2026-12-04-coverage-gaps.md` proposes official and near-primary feeds for AI, security,
  infra, Rust and mobile, with tiers. They are followed one by one through `follow-source`, only when Li says so.
- **Pruning**: `sources.py status prune` lists dead subscriptions, `ignore`-tier feeds and duplicates (keeping the
  most recently active copy). It is read-only. Unsubscribing in Feedbin is not built: it would be a second exception
  to the GET-only rule, so it waits for Li to agree to a specific list.
- **Cap** (guess): `other_area_max` 8 → 12, since the new inputs compete for the same section. The threshold
  (`other_area_min` 2.0) is unchanged, so weak stories still stay out.

## Consequences
- A daily run makes about 40 more GETs to github.com (~5 s in parallel). If github.com fails, the step reports it
  and the run goes on.
- The watchlist and levels are first guesses. Tune them from the digests: drop repos whose releases Li skips,
  raise noisy repos to `major`.
- The page shows the new channel kind with its fallback badge ("GITHUB") until `page/digest.html` gets a `github`
  entry in `CHANNELS` and is republished.
- Pruning makes the registry and the weekly activity check cheaper, but changes nothing in scoring: dead feeds
  produce no entries.
