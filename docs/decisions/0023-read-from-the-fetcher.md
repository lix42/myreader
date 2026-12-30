# 0023: The digest can read from our fetcher; dry run beside Feedbin first

Date: 2026-12-30 · Status: proposed. Builds the read path 0012 and 0016 left for the cutover.

## Context
- The fetcher (0012) has collected RSS since Dec 5 and email newsletters since Dec 10 (0016), but the digest read only
  GitHub releases from it (0022).
- Measured 2026-12-30 over three weeks: the fetcher has 958 of Feedbin's 974 RSS entries (705 of 710 without the
  `ignore` tier), and all 11 issues from the 7 newsletters that moved to our address. It sees a post a median 47 minutes
  after Feedbin, and 5% of them 9 hours or more after, so some stories land a digest later.
- Li wants the reading built now but no total switch: Feedbin stays the source while the fetcher is dry-run beside it
  for a few days.
- Sources followed only in our fetcher have no Feedbin copy, so they need this path to reach the digest at all.

## Decision
- `selffetch.py pull` writes the fetcher's RSS posts and newsletter issues of the entries window to
  `data/entries_self.json` in Feedbin's entry shape. Issues get their HTML from R2; the sign-up confirmation the Worker
  flagged for each sender is left out, so extract never queues its links. Everything after `extract` is unchanged.
- `signals.json` → `read_from` picks the source per kind, `feedbin` or `self`. Both start as `feedbin`.
  - `rss: self` takes every RSS entry from the fetcher.
  - `newsletter: self` takes the issues received by email and keeps Feedbin's copy of every other issue, so senders that
    haven't moved still arrive.
  - RSS sources with registry channel `self` are read from the fetcher whatever the setting says.
- Without a fresh pull (failed or older than 12 hours) extract reads everything from Feedbin and says so.
- `selffetch.py dry-run`, after `finalize`, builds the run again as if both kinds said `self`, with the same signals and
  candidate cut, and reports which of today's cards would have been lost (not in the fetcher, or ranked too low), which
  candidates only the fetcher has, and newsletter issues that never arrived. A lost story the fetcher has by a later run
  is marked as late. The last 21 runs are kept under `dry_run` in `state.json`, so in D1's `kv`; no migration.
- The dry run doesn't call Claude again. It answers "would this card's story still have been classified", not what its
  final score would be.

## Consequences
- Switching is a one-word config change per kind and can be reverted the same way. Li decides when, from the dry run.
- A backtest over the 12 runs from Dec 15 to Dec 30 found 93 of the 94 cards that came from feeds or newsletters in
  the fetcher at run time. The other one was late. It checked presence, not ranking.
- RSS snippets from the fetcher are 300 characters (0012), against up to 600 from Feedbin's content (0015). Article
  summaries (0017) don't depend on them; the classifier's fallback summaries get thinner.
- Still tied to Feedbin after a switch: the registry's activity and cadence, which the fetcher schedules by, and the
  senders that haven't moved. Both have their own tasks.
