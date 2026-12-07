# 0014: The fetcher Worker redeploys from CI on merge to main

Date: 2026-12-07 · Status: accepted. Amends 0012's "deploying is a separate step that Li approves".

## Context
- The fetcher Worker (`fetcher/`, 0012) was deployed by hand from Li's Mac with `wrangler login` on 2026-12-05.
  Every later change needed another manual `npm run deploy`, so main and the running Worker could drift.
- CI (`ci.yml`, PR #7) already runs the fetcher's `tsc` and vitest on every PR.
- Li asked (2026-12-07) for redeploys to happen in the CI pipeline.

## Decision
- `.github/workflows/deploy-fetcher.yml` runs on a push to `main` that touches `fetcher/`, `cloud.json` or the
  workflow itself, and on manual dispatch. It runs the fetcher's type check and tests again, checks the
  `wrangler.jsonc` D1 binding against `cloud.json`, then runs `npm run deploy` (`wrangler deploy`).
- Merging a PR that changes `fetcher/` is Li's go-ahead to deploy it. Nothing deploys from a PR branch.
- Credentials: one account-owned Cloudflare API token with only **Workers Scripts: Edit**, stored as the
  `CLOUDFLARE_API_TOKEN` secret of a GitHub environment named `cloudflare`. The account id is read from
  `cloud.json`. The token never reaches PR runs (forks and branches don't get environment secrets).
- Deploys are serialized (`concurrency: deploy-fetcher`, never cancelled mid-way).
- **D1 migrations stay manual.** A fetcher change that needs a new migration must have `pipeline.py d1-migrate`
  run before its PR merges, or the new code deploys against the old schema.

## Consequences
- The running Worker follows `main`. Rollback is reverting the PR (which redeploys) or `wrangler rollback`.
- The token can deploy any Worker in the account; scope it to the `myreader-fetcher` Worker if the token UI offers
  per-Worker scope. It has no D1, R2 or DNS access.
- Until the secret exists, the deploy job fails with a message pointing at `fetcher/README.md`.
