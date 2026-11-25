# 0005: Interest profile and source expansion are built up over time

Date: 2026-11-25 · Status: accepted (direction), implementation deferred

## Decision
- Do **not** seed interests from Feedbin stars or read state. The 2026-11-25 exploration showed those signals are
  stale or noisy. Build the profile progressively from feedback on the digests.
- Treat sources on two axes, and expect both to grow:
  - **Content sources**: authors, publications, projects.
  - **Channels**: RSS, newsletters, social media, aggregators.
- Expansion loop (the old RSS habit, generalized): interesting post → its author → the author's other channels
  (blog feed, newsletter, social accounts) → proposed as candidate sources → accepted ones join the registry.
- Feedbin is the starting point only. Social tracking and the newsletter receiver need the self-hosted service.

## Open
- The feedback mechanism on the digest page (e.g. per-item keep/skip/follow-author stored in the artifact's data).
- A source registry format (`sources.yaml`?) that records channel type, tier, provenance and the date it was added.
