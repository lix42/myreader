# Daily digest runbook (followed by the weekday scheduled task)

Digest page: https://claude.ai/artifact/DFRcvPixEYigqwuoZ8zaah (slug `63313fb7-9149-4663-808f-7aa2566ee71e`)
Run all shell steps on the Mac (device shell) in the `reader` folder. `D` = today's date (YYYY-MM-DD, America/Los_Angeles).
Rules: GET-only against Feedbin; never print `feedbin.env`; never delete files; don't push git anywhere.

1. **Fetch**: `python3 pipeline.py fetch`
2. **Sync votes** (0006): `db_query` the page's `votes` collection, ordered by `updatedAt`, limit 1000. Write the
   returned documents as a JSON array of `{id, data}` to `data/runs/D/votes.json` (a python one-liner writing
   json.dumps of what you read; `mkdir -p` first), then `python3 pipeline.py sync-votes data/runs/D/votes.json`.
3. **Extract**: `python3 pipeline.py extract`. Repeat while it says "re-run extract".
4. **Signals**: `python3 pipeline.py signals`
5. **Candidates**: `python3 pipeline.py candidates`, then print `data/runs/D/candidates.json` compactly
   (id, pre, primary, hn points, publishers, first title, url, first snippet).
6. **Classify**: write `data/runs/D/llm.json` with an entry for **every** candidate id:
   `{"<id>": {"area", "impact", "impact_type", "title"?, "summary"?, "merge_into"?, "entity_key"?}}`
   - `area`: frontend | ai | rust | mobile | security | infra | systems | industry | science | other.
     Node/Deno/Bun, browsers, web platform, JS/TS tooling, and React Native libraries in web newsletters count as frontend;
     pure native mobile counts as mobile.
   - `impact` 0..1: 0.8+ major release of a widely used tool, cross-engine platform change, serious security incident or
     supply-chain attack, landmark result; 0.5–0.7 notable release, new platform proposal, significant shutdown/policy;
     0.2–0.4 good deep dive, minor release, opinion with traction; 0–0.1 sponsor, job, self-promo, off-topic, personal posts.
   - `merge_into`: the id of the canonical story when several candidates cover the same thing (same release or incident).
   - `title` + `summary` (1–2 sentences, why it matters to a senior frontend engineer, facts only from the snippet/title)
     for every story with impact ≥ 0.4 or HN ≥ 300. Never invent details.
7. **Finalize**: `python3 pipeline.py finalize`, then print `data/runs/D/digest.json`.
8. **Publish**: `db_get` `digests/D` (for ifVersion if it exists), then `db_write` op `set` at `digests/D` with the digest
   JSON as the document. Copy it exactly as printed.
9. **Commit**: no commit is needed for data (`data/` is gitignored). Only commit if you changed code/config, and say so.
10. **Report**: one short message with the page link, the top 3 titles, and any step that failed or looked off
    (e.g. 0 items fetched, resolver failures, Feedbin 401).
