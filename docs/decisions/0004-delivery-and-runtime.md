# 0004: Delivery and runtime

Date: 2026-11-25 · Status: accepted

- **Cadence**: weekdays only.
- **Delivery**: a claude.ai artifact page (one page, updated per run, with history kept inside the page).
- **Runtime**: a scheduled task. Fetching runs in the Mac VM because the credential lives there. The Mac must be
  awake. A self-hosted service is planned later and will replace this (it is also required by 0005).
- **Repo**: local git only for now, with no remote. Raw data and secrets are not committed.
