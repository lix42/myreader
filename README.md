# myreader

Personal-scale tech news routine: find and summarize important tech news (frontend first, but not only),
learn interests over time, and grow the set of content sources and channels beyond the starting point.

Status: phase 0. Feedbin API is the only input; a weekday scheduled task builds a digest artifact.

## Layout

- `feedbin_fetch.py`: read-only Feedbin v2 client (GET only). Credentials are read from `feedbin.env` (gitignored).
- `analyze.py`: exploratory stats over `cache/` → `cache/analysis.json`.
- `tiers.json`: source tiers and the keyword gate (hand-edited config).
- `docs/decisions/`: decision records (append-only; supersede rather than rewrite).
- `docs/findings/`: dated write-ups from exploration runs.
- `cache/` (gitignored): raw API pulls.

## Setup

```
cat > feedbin.env <<X
FEEDBIN_EMAIL=...
FEEDBIN_PASSWORD=...
X
chmod 600 feedbin.env
python3 feedbin_fetch.py meta
python3 feedbin_fetch.py entries 60
python3 analyze.py
```
