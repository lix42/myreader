# 0022: GitHub releases are read through the fetcher Worker

Date: 2026-12-22 · Status: proposed. Supersedes how 0013 reads the watchlist; everything else in 0013 stands.

## Context
- Since 0013 the `releases` step read `github.com/<repo>/releases.atom` straight from the run. In the cloud routine
  every one of the 38 repos answered HTTP 403, on every run from at least Dec 7.
- The 403 doesn't come from GitHub. The cloud session's network proxy answers it: a Claude Code cloud session may
  reach only the GitHub repositories configured for it, on github.com and api.github.com alike ("sessions are bound to
  their configured repositories"). The watchlist repos are other projects' public repos, so no token, User-Agent or
  switch to the REST API gets through. Reproduced 2026-12-22 from a cloud session.

## Decision
- The fetcher Worker (0012), which runs on Cloudflare with an open network, polls each watchlist repo's
  `releases.atom` alongside the registry's RSS feeds. A repo's `fetch_state` and `fetched_items` rows have
  `source_id` `gh:<owner>/<repo>` and `kind = 'release'`. They are not registry sources: `watchlist.json`, bundled
  into the Worker at build time, is their registry. They poll every `interval_hours.active_unknown` (3 h), and take at
  most half of a run's `batch`, so registry feeds still get polled when all the repos come due together.
- `pipeline.py releases` reads those rows from D1 (`kind = 'release'`, published inside `window_days`) and applies the
  same tag, level, pre-release and `per_repo` rules as before. It names the repos the fetcher hasn't read in the last
  day. No migration: `kind` is free text.

## Consequences
- A change to `watchlist.json` takes effect when the Worker redeploys, so it is in `deploy-fetcher.yml`'s paths.
- Until the Worker deploys and runs once, the step reports every repo as not fetched yet and adds no releases, as now.
- Releases now depend on the Worker. `selffetch.py status` shows the release feeds' health on their own line.
