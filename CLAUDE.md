# CLAUDE.md

Context for Claude sessions working in this repo, including the weekday scheduled digest run.

## What this is
Li's tech news routine. Li is a very senior frontend engineer, so write summaries and explanations at that level
and skip the basics. Scope is important tech news in general, with frontend as the primary lens.
Start with `README.md`, then `docs/decisions/` for why things are the way they are.

## Hard rules
- **Feedbin: GET only**, with one exception: `sources.py add` may subscribe a feed **Li asked to follow**
  (skill `follow-source`, 0011). The scheduled run never subscribes in Feedbin; it registers the
  feeds Li pressed Follow on for our own fetcher only (0024). Never mark entries read, star, unsubscribe or change
  anything else in the account.
- **Never print, copy or move `feedbin.env` or `cloudflare.env`**, the `FEEDBIN_*` or `CLOUDFLARE_API_TOKEN` environment variables, and never put credentials
  in code, output, commits or the artifact.
- **Newsletter links**: never follow unsubscribe, preference, share or account links. Keep the `skip_*` filters in
  `signals.json` ahead of any resolution, and decode trackers locally where possible.
- **Don't commit `data/`, `cache/` or secrets.** They hold copyrighted newsletter content and Li's reading and
  feedback history.
- **Don't delete files** without asking Li first.
- **The digest page source is `page/digest.html`** (0010). Edit the file, publish it to the same artifact URL
  (`page/README.md`), and commit both together. Keep the data contract with `pipeline.py` intact.
- **Cloudflare: only the ids in `cloud.json`.** The token reaches every D1 database and R2 bucket in the account
  (other projects' production data included). Never query, write or delete anything else. Never delete R2 objects
  or D1 rows by hand; `state-push` and `notes-push` are the only writers, plus `sources.py` for the `sources` and
  `source_suggestions` tables (0011), plus the fetcher Worker for `fetch_state` and `fetched_items` (0012) and the
  `mail_bucket` R2 bucket (0016; its objects expire through the bucket's lifecycle rule), plus `ideas.py` for the
  `demo_ideas` table (0018).
- **The fetcher Worker (`fetcher/`, 0012) deploys from CI when a change to it merges to `main`** (0014), so merging is
  Li's go-ahead. Never run `wrangler deploy` by hand otherwise. D1 migrations stay manual and only when Li says so.
- **The source registry lives in D1** (0011): every RSS feed and newsletter we collect, its status and cadence.
  Follow new sources with the `follow-source` skill, so Feedbin and the registry stay in step.
  The page's Follow button is the exception: it registers for our fetcher only (0024).
- **Run state and the FE demo-ideas table live in D1** (0009, 0018). Cloud runs start with `state-pull` and must
  `state-push` (and `ideas.py add`) before they end, or the run's state is lost. The old `demo-ideas.md` in R2 is
  an archive since 0018; the page shows the table from `demo_ideas/all`.

## Working conventions
- **Decisions**: a non-trivial change to scope, scoring, data or architecture gets a new record in
  `docs/decisions/NNNN-*.md` (context → decision → consequences). Supersede old records instead of rewriting their history.
- **Config over code**: tiers, publishers, thresholds and interests live in the JSON files. Tune those first.
- **`interests.json` is Li's.** Only change stated interests when Li states them. Learned interests go to
  `data/interests_learned.json`.
- **Tests**: run `mypy` and `pytest` (and `npm run typecheck && npm test` in `fetcher/`) before pushing; CI runs
  them on every PR. New pure logic gets a test in `tests/`. Tests must not reach the network or any account.
- **Types**: every function outside `tests/` has a full signature; mypy enforces it for the modules listed in
  `pyproject.toml`. Registry rows are `sources.Source`, clustered stories `pipeline.Story`, other records `pipeline.Row`.
- **Pipeline steps are resumable and idempotent per run date.** `finalize` can be re-run for the same day. Each
  shell step must fit one short call (about 150 s).
- **Scoring is deterministic in `pipeline.py`.** The LLM step only supplies features (area, impact, tags,
  merges, summary) through `llm.json`. Never hand-edit scores.
- **Summaries**: 2–3 sentences, the substance first, then why it matters, so Li can decide whether to open the post
  (0015). `reader.py` has Haiku write them from the article itself (0017); classify summaries are the fallback and use
  only facts from the title or snippets. Never invent details. Never store article text (memory only).
- **Tags**: lowercase slugs, entities first, reuse existing slugs. A synonym splits the learned signal.
- **Don't republish a digest Li has already seen** with a different story set. Ranking changes apply from the next run.

## Known quirks
- Feedbin paginates with a non-standard `Links` header, and `since` filters on `created_at`, not `published`
  (re-imported archives look new).
- Cooperpress newsletters (JavaScript Weekly, Frontend Focus, Node Weekly, React Status) count as **one** publisher.
- Feedbin newsletter subscriptions have pseudo feed URLs `http://<sender-domain>?<40 hex>`. Substack sends all of them
  from `substack.com`, so their origin is learned from the posts they carry (0011).
- Reddit and Bluesky refuse unauthenticated requests. They're deferred to a future self-hosted service.
- Feedback is positive-unlabeled. Li rarely presses 👎, so opens and seen-but-skipped stories carry the
  negative signal (0007).

## Where things are headed
A self-hosted service (own RSS fetcher, newsletter receiver, social tracking, source expansion from post → author →
channels) will eventually replace the Feedbin dependency (0005). It started as the `fetcher/` Worker on the same D1
(0012): it polls RSS in shadow mode and receives email newsletters on `n.xuli.dev` (0016, pilot forwards to Feedbin).
Next channels, in Li's order: social feeds, then sites without RSS.
