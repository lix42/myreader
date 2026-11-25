# 0002: Scope and source tiers

Date: 2026-11-25 · Status: accepted

## Decision
- Scope is **important tech news in general**: frontend is the primary lens, but important AI, Rust, mobile, infra
  and other news must surface too.
- Tiers live in `tiers.json`:
  - **t1_frontend**: read every item, extract newsletter links, summarize anything notable.
  - **t2_eng_ai**: included in the digest. Items are ranked by importance (0003), not dropped.
  - **t3_keyword_gated**: high-volume general feeds (The Verge, Daring Fireball, ...). Only items whose title matches
    `t3_keywords` or that score high on importance get through.
  - **ignore**: not fetched for the routine.
- The stored interest signals (stars, read state) are **not** used for seeding (see 0005).
