# 0027: Refresh active feeds just before the digest run

Date: 2027-01-01 · Status: proposed. Adds to the schedule in 0012.

## Context
- The weekday digest starts at 8:40 AM PT, but active feeds are polled every 1 to 12 hours on their own clocks, so a post
  can be up for hours before the fetcher sees it. Against Feedbin, 74 of 705 posts would have slipped to the next digest
  (measured 2026-12-30), and capping the interval at 2 hours would still lose 45.
- From the fetcher's own data (Dec 9 to Jan 1), 157 of 773 posts from active feeds were published before a run and first
  seen after it. Only 14 of them were published after 8:00 that morning.
- The digest already reads GitHub releases from the fetcher (0022), so they slip today: 38 of 426 by the same count, 6
  of them published after 8:00.

## Decision
- `signals.json` → `fetcher.prerun`: on weekdays, healthy active feeds and the watchlist's releases come due at 8:00 AM
  Pacific, whatever their interval. The time zone is in the config, so daylight saving needs no change.
- It's a rule in `schedule.ts`, applied when a poll sets `next_fetch_at`. A poll due later moves up to 8:00. One due
  within the hour before waits for it, so a feed isn't polled twice in that hour. Nothing new to run, and no migration.
- Active feeds go ahead of slow, dormant and dead ones in every batch. Otherwise a backlog of dead feeds, which come due
  in clumps of 100 or more, could use up the batches before the run.
- Left alone: slow and quieter feeds (they posted once in three weeks), failing feeds (they keep their backoff) and
  feeds that sent Retry-After.

## Consequences
- The Worker reads 40 feeds per 10 minutes, so 8:00 to 8:30 fits 160. Today that is 87 active feeds and 38 repos, 125.
  As it nears 160, move `start` earlier or raise `batch`.
- A post published between a feed's turn (8:00 to 8:30) and the run still waits for the next digest.
- About one more poll per active feed per weekday, mostly answered 304.
- The fixed clock time has to follow the scheduled task: if the run moves, move `prerun.start` with it.
- A change to `signals.json` alone doesn't redeploy the Worker. Run "Deploy fetcher" from the Actions tab after one.
