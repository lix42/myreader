# myreader fetcher

The self-hosted fetcher from [0012](../docs/decisions/0012-self-hosted-fetcher.md): a Cloudflare Worker that polls
the RSS sources in the D1 registry every 10 minutes and stores new items in D1 (`fetch_state`, `fetched_items`).
It also polls the `../watchlist.json` repos' `releases.atom` (`kind = 'release'`, [0022](../docs/decisions/0022-releases-through-the-fetcher.md)),
because the cloud run can't reach them on github.com.
It also receives email newsletters ([0016](../docs/decisions/0016-email-newsletter-receiver.md)). Social feeds and
pages without RSS come next, in that order.

| Path | What |
| --- | --- |
| `src/index.ts` | Worker entry: the cron handler, the email handler (and a 404 for HTTP) |
| `src/mail.ts` | One received newsletter: forward to Feedbin (pilot), check SPF/DKIM, store the HTML in R2 and the issue in D1 |
| `src/channels/email.ts` | MIME → issue: sender (List-Id, else From), subject, date, web version link, cleaned HTML |
| `src/poll.ts` | One run: due sources (not feeds with tier `ignore`) → fetch → parse → new items and state, then prune |
| `src/channels/rss.ts` | RSS 2.0 / RDF / Atom / JSON Feed parser. Later channels go next to it |
| `src/schedule.ts` | Poll interval from registry status, cadence and errors, and the refresh before the digest run ([0027](../docs/decisions/0027-refresh-before-the-digest-run.md)) |
| `src/http.ts` | Conditional GET with timeout, size cap and charset decoding |
| `src/store.ts` | D1 queries (reads `sources` and the watchlist repos' state; writes only `fetch_state` and `fetched_items`) |
| `test/` | Vitest, with a D1 stand-in on `node:sqlite` built from `../migrations`; fixture emails in `test/fixtures/mail/` |

Settings live in `../signals.json` under `fetcher`, and the release repos in `../watchlist.json`; both are bundled at
build time.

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

## Email newsletters (0016)

Mail to the newsletter address reaches `email()` through Cloudflare Email Routing. For each message the Worker:
forwards it to Feedbin when the `FEEDBIN_FORWARD_TO` secret is set (the pilot), drops it if over 5 MB or if SPF and
DKIM both fail, stores the cleaned HTML at `mail/<first-seen date>/<item_id>.html` in the `myreader-mail` bucket, and
writes one `fetched_items` row (`kind = 'newsletter'`) plus the sender's `fetch_state` row. The newsletter is
identified by its `List-Id`, else its From address; `sources.py sync` registers new senders (`channel = 'self'`).
`python3 selffetch.py status` lists senders, issues and sign-up confirmations.

One-time setup, in this order (the deploy fails while the bucket is missing):

1. **R2 bucket** `myreader-mail` (the `mail_bucket` in `../cloud.json`), with an object lifecycle rule that deletes
   objects 30 days after upload (`fetcher.retention_days`). Nothing else deletes them.
2. **Merge** the change: CI deploys the Worker with the `MAIL` binding and the email handler.
3. **Email Routing on `n.xuli.dev` only.** xuli.dev's own mail is on Fastmail, so never enable routing on the apex:
   the dashboard's onboarding can replace the apex MX records. Enable the subdomain with
   `POST /zones/<xuli.dev zone>/email/routing/dns` and `{"name": "n.xuli.dev"}`, save the apex MX records first, and
   check them right after. (Done 2026-12-08. Creating the rule flips the apex's Email Routing to "enabled" with
   status "misconfigured", because the apex MX still point at Fastmail. That is expected: **never press the
   dashboard's fix-records button for xuli.dev**, which would move its mail to Cloudflare.) Then add a routing rule for the (unguessable) newsletter address → Worker
   `myreader-fetcher`. The address never goes in the repo.
4. **Pilot forwarding**: add Li's Feedbin newsletter address as a verified Email Routing destination (the
   verification mail arrives as a Feedbin entry; Li opens and confirms it), then
   `npx wrangler secret put FEEDBIN_FORWARD_TO` with that address. Remove the secret at cutover.
5. Send a test newsletter (or sign up for one), and check `selffetch.py status` shows it.

The Worker has no public URL (`workers_dev` and `preview_urls` are off); it only runs on its cron.

Undo: delete the Worker (or remove its cron) in the Cloudflare dashboard. The two tables can stay; nothing else
reads them yet.
