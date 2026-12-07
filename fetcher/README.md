# myreader fetcher

The self-hosted fetcher from [0012](../docs/decisions/0012-self-hosted-fetcher.md): a Cloudflare Worker that polls
the RSS sources in the D1 registry every 10 minutes and stores new items in D1 (`fetch_state`, `fetched_items`).
v1 is RSS only. Email newsletters, social feeds and pages without RSS come next, in that order.

| Path | What |
| --- | --- |
| `src/index.ts` | Worker entry: the cron handler (and a 404 for HTTP) |
| `src/poll.ts` | One run: due sources → fetch → parse → new items and state, then prune |
| `src/channels/rss.ts` | RSS 2.0 / RDF / Atom / JSON Feed parser. Later channels go next to it |
| `src/schedule.ts` | Poll interval from registry status, cadence and errors |
| `src/http.ts` | Conditional GET with timeout, size cap and charset decoding |
| `src/store.ts` | D1 queries (reads `sources`; writes only `fetch_state` and `fetched_items`) |
| `test/` | Vitest, with a D1 stand-in on `node:sqlite` built from `../migrations` |

Settings live in `../signals.json` under `fetcher` and are bundled at build time.

## Develop

```
npm install          # .npmrc sets legacy-peer-deps: npm 10.9 crashes resolving vitest 4's peers without it
npm test
npm run typecheck
```

Run it locally against sample feeds in the Workers runtime (local D1 only, nothing touches Cloudflare):

```
npx wrangler d1 execute myreader --local --file ../migrations/0002_sources.sql
npx wrangler d1 execute myreader --local --file ../migrations/0003_fetcher.sql
# insert a few `sources` rows with --local --command, serve feeds on localhost, then:
npx wrangler dev --local --test-scheduled
curl "http://127.0.0.1:8787/__scheduled?cron=*/10+*+*+*+*"
```

## Deploy

Merging a change to `fetcher/` into `main` redeploys the Worker from CI (`.github/workflows/deploy-fetcher.yml`,
0014): type check, tests, a check that the D1 binding matches `../cloud.json`, then `npm run deploy`. Run it by hand
from the Actions tab ("Deploy fetcher" → Run workflow) to redeploy without a change.

- **D1 migrations are not automatic.** If a change needs one, run `python3 pipeline.py d1-migrate` from the repo
  root before merging (Li's call).
- **One-time setup**: create an account-owned Cloudflare API token (dashboard → Manage Account → Account API
  Tokens) with only *Account → Workers Scripts → Edit*, then add it as the secret `CLOUDFLARE_API_TOKEN` in a
  GitHub environment named `cloudflare` (repo Settings → Environments). The account id comes from `cloud.json`.
- Watch the first runs in the Worker's logs (`fetch_run` lines), or `python3 selffetch.py status`.

The Worker has no public URL (`workers_dev` and `preview_urls` are off); it only runs on its cron.

Undo: delete the Worker (or remove its cron) in the Cloudflare dashboard. The two tables can stay; nothing else
reads them yet.
