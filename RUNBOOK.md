# Daily digest runbook (followed by the weekday scheduled task)

Digest page: https://claude.ai/artifact/KASwug8xk5Z9uivqkZsfs7 (created 2026-12-01 in the cloud account; the old Mac-account page is retired)
Runs in a claude.ai cloud session (environment `TechDaily`, 0009): run every shell step in the repo checkout. The
environment sets `TZ=America/Los_Angeles` and placeholder `FEEDBIN_*` values; the session proxy injects the real
Feedbin and Cloudflare credentials. `D` = today's date (YYYY-MM-DD, America/Los_Angeles).
Rules: GET-only against Feedbin; never print credentials; never delete files; touch only the Cloudflare ids in
`cloud.json`; don't push git unless a code/config change needs it (step 9). `db_query` / `db_get` / `db_write` below
mean the artifact db tools (ArtifactData `query` / `get` / `set`) on the digest page.

0. **Restore state**: `python3 pipeline.py state-pull`. If it fails, stop
   and report it. Do not run on empty state, because it would re-report old stories as new.
1. **Fetch**: `python3 pipeline.py fetch`
1a. **Sources** (0011): `python3 sources.py sync` (Feedbin subscriptions → the D1 registry, activity, and
   `data/sources.json`, which extract reads for tiers). If it fails, report it and continue: the digest still works,
   only registry tiers and origin markers are missing.
1a.1. **Our fetcher's entries** (0023): `python3 selffetch.py pull`. Extract reads from it the sources only our fetcher
   follows, plus whatever `signals.json` → `read_from` points at it. If it fails, report it and continue: extract then
   reads everything from Feedbin.
1b. **Newsletter sign-ups** (0016): `python3 sources.py confirm`. It clicks the confirm link of sign-up confirmations
   that reached the newsletter address, but only for newsletters Li follows or asked to follow (`follow-source`).
   Never click any other link in a newsletter yourself. Senders it lists "for Li" go in the report so Li can confirm
   them by hand if wanted. If it fails, report it and continue.
2. **Sync feedback** (0006, 0007): `db_query` the page's `votes` collection (ordered by `updatedAt`, limit 1000) and the
   `events` collection (documents are per digest date with `opens` and `seen` maps; read all of them, limit 100), and the
   `follows` collection (limit 1000; Li's Follow clicks, 0024; a missing collection is an empty list). Write
   `{"votes": [{id, data}...], "events": [{id, data}...], "follows": [{id, data}...]}` to `data/runs/D/feedback.json` (`mkdir -p` first; use a python
   one-liner with json.dumps of what you read), then run `python3 pipeline.py sync-votes data/runs/D/feedback.json`
   and `python3 pipeline.py interests`.
2a. **Follow clicks** (0024): `python3 sources.py follows data/runs/D/feedback.json`. Sources Li pressed Follow on, under
   "Sources to consider", are registered for our own fetcher. It never writes to Feedbin. If it fails, report it and
   continue: the requests stay on the page and the next run applies them. The report (step 10) names the
   sources it followed or failed on.
3. **Extract**: `python3 pipeline.py extract`. Repeat while it says "re-run extract".
3a. **Source suggestions** (0011): `python3 sources.py suggest`. Liked or opened stories whose site no live source
   covers get a feed lookup. New ones are printed for the report. It never subscribes. If it fails, report it and continue.
3b. **First-issue parse check** (0016): `python3 sources.py parse-check`. For each newsletter received by email whose
   first issue hasn't been checked, it prints what extract makes of the issue and saves the email's HTML. Read that
   HTML yourself and list the story links a reader would click (skip ads, sponsors, social and account links), then
   compare with extract's list: missing stories, wrong titles, wrong targets, junk. Record the verdict with
   `python3 sources.py parse-check --done <source_id> "<ok | what was wrong>"`. Report each check in one line, and
   for a mismatch push a parser fix with a test to a new `claude/` branch (step 9). Only the first issue per
   newsletter is checked. Reading the saved HTML is fine; never open a link in it.
4. **Signals**: `python3 pipeline.py signals`
4a. **Releases** (0013, 0022): `python3 pipeline.py releases` (stable releases of the `watchlist.json` repos, which the
   fetcher Worker reads from GitHub into D1).
   If it fails, report it and continue.
5. **Candidates**: `python3 pipeline.py candidates`, then print `data/runs/D/candidates.json` compactly
   (id, pre, primary, hn points, publishers, first title, url, and every snippet in full: they are the only facts the
   summaries may use).
5a. **Read** (0017): `pip install -q -r requirements.txt`, then `python3 reader.py`. Repeat while it says "re-run read".
   It fetches each candidate's article and has Haiku write the summary into `data/runs/D/read.json`. Article text is
   never stored. If it prints "skipped" (no `MYREADER_ANTHROPIC_API_KEY`) or many failures, report it and continue: finalize
   falls back to the classify summaries below.
6. **Classify**: write `data/runs/D/llm.json` with an entry for **every** candidate id:
   `{"<id>": {"area", "impact", "impact_type", "tags", "title"?, "summary"?, "merge_into"?, "entity_key"?}}`
   - `tags` (required, 2–5 lowercase slugs): the specific entities first (`solid`, `astro`, `angular`, `react`, `nextjs`,
     `webkit`, `chrome`, `nodejs`, `claude`, `openai`, `rust`...), then 1–2 topics (`signals`, `css-feature`,
     `supply-chain`, `ai-agents`, `framework-release`...). Reuse slugs that already appear in `interests.json` and
     `data/interests_learned.json`; never coin a synonym for an existing slug.
   - `area`: frontend | ai | rust | mobile | security | infra | systems | industry | science | other.
     Node/Deno/Bun, browsers, web platform, JS/TS tooling, and React Native libraries in web newsletters count as frontend;
     pure native mobile counts as mobile.
   - `impact` 0..1: 0.8+ major release of a widely used tool, cross-engine platform change, serious security incident or
     supply-chain attack, landmark result; 0.5–0.7 notable release, new platform proposal, significant shutdown/policy;
     0.2–0.4 good deep dive, minor release, opinion with traction; 0–0.1 sponsor, job, self-promo, off-topic, personal posts.
   - `merge_into`: the id of the canonical story when several candidates cover the same thing (same release or incident).
   - `title` + `summary` for every story with impact ≥ 0.2 or HN ≥ 300 (0015). Read `data/runs/D/read.json` first:
     when a story has a summary from its article (`ok: true`), use it to judge impact and skip writing a summary
     (finalize prefers the article summary, 0017); still write one for the rest. The summary lets Li decide whether to
     open the post without opening it: 2–3 sentences, about 40–70 words. First the concrete substance (what shipped
     or changed, the key claim or finding, the specifics the snippets give: versions, APIs, numbers, who), then why it
     matters to a senior frontend engineer or who should read it. Don't restate the title. Facts only from the
     snippets/title; never invent details. When the snippets are thin, write less rather than pad.
7. **Finalize**: `python3 pipeline.py finalize` (applies stated + learned interests; muted tags are hidden unless
   impact ≥ 0.85, and listed under `muted`), then print `data/runs/D/digest.json`.
7.1. **Fetcher dry run** (0023): `python3 selffetch.py dry-run`. It shows what today's digest would have lost or
   gained reading from our fetcher; it changes nothing in the digest. Run it before 7a, which saves its history. If it
   fails, report it and continue.
7a. **Save state**: `python3 pipeline.py state-push` (changed rows only; safe to repeat).
7b. **Demo ideas** (0018): for published stories that introduce a concrete web API or platform feature (HTML/CSS/JS,
   browser APIs, or React/Solid/etc. features) that could be shown in a small live demo, write
   `data/runs/D/ideas.json`: a JSON list of `{feature, url, source_title, via, digest_date, story_id, why, demo_angle}`
   (`feature` names the API, with `code` in backticks; `via` = the card's channel names joined with " / "; `why` = what
   shipped or changed, facts from the title, snippets or article summary only; `demo_angle` = what a small demo would
   show, and "note engine support at demo time" when support is partial). Also add any story Li calls out for the demo
   project (`"added_via": "li"`). Then `python3 ideas.py add data/runs/D/ideas.json`: it skips URLs already in the
   `demo_ideas` table and writes `data/demo_ideas.json` for step 8. With no new ideas, write `[]` and still run it.
   `python3 ideas.py list` prints the table.
   (The digest now also carries `via`/`origin` per card, `source_suggestions` and the `tail` (0012); publish it exactly
   as printed. The tail makes the document about 30–45 KB larger; `thresholds.tail_max` caps it.)
8. **Publish**: `db_get` `digests/D` (for ifVersion if it exists), then `db_write` op `set` at `digests/D` with the digest
   JSON as the document. Copy it exactly as printed. Then `db_get` `demo_ideas/all` and `db_write` op `set` there with
   the contents of `data/demo_ideas.json` (the page's "Ideas" view, 0018).
9. **Commit**: no commit is needed for data (state and demo ideas are in D1, `data/` is gitignored). Only commit if you
   changed code/config: push it to a new `claude/` branch, never `main`, and say so in the report.
   **Follow-up replies**: if Li replies in the run's session saying they reacted to the digest (votes, opens),
   re-run step 2 right away (re-read `votes`, `events` and `follows`, rewrite `feedback.json`, `sync-votes`, `interests`) and step 2a, then
   `state-push`, and report the new counts. Don't republish the digest.
   If Li replies asking to follow a source (a suggestion or a URL), use the `follow-source` skill.
   If Li replies about a demo idea (add one, or mark one planned / built / dropped), use `ideas.py add` or
   `ideas.py status IDEA_ID STATUS [--note TEXT]` (the id is in the first column of `ideas.py list --all`), then republish
   `demo_ideas/all` from `data/demo_ideas.json` as in step 8.
10. **Report**: one short message with the page link, the top 3 titles, and any step that failed or looked off
    (e.g. 0 items fetched, resolver failures, Feedbin or Cloudflare 401, a failed state-push). Add one line on
    sources: new sources to consider from step 3a (origin + feed), and from step 1a any new or unsubscribed sources
    and newsletters that arrived, from step 1b the sign-ups confirmed or waiting for Li, and from step 3b each
    first-issue parse check (ok, or what was wrong). Add one line on the fetcher dry run: cards kept of today's total,
    each lost card with its reason, and the running total. Say "To follow one,
    reply: follow <feed>".

## On request (not part of the daily run)
- **Follow a source / what do we follow**: the `follow-source` skill (`sources.py lookup`, `add`, `add-newsletter`,
  `status`, `dismiss`).
- **Schema change**: add `migrations/NNNN_*.sql`, run `python3 pipeline.py d1-migrate`, and update `STATE_TABLES` in `pipeline.py`.
- **Local db copy** / **seeding a new page**: follow `docs/setup.md` section 4 (`db-import`, `db-seed`).
