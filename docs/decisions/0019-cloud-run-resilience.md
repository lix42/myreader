# 0019: Retry Cloudflare throttling, and the summarizer's own key variable

Date: 2026-12-15 · Status: accepted. Amends 0009 (D1 client) and 0017 (where the Anthropic key lives).

## Context
- The 2026-12-15 8:40 run stopped at `state-push`: the very first D1 request got HTTP 429, code 971 ("please wait
  and consider throttling your request speed"), and six manual tries over 12 minutes failed the same way. A re-run an
  hour later pushed the same state (about 18 requests) without a single 429. Code 971 is Cloudflare's general API
  throttle; it also trips on shared egress IPs, which cloud sessions use. `cloudstore._req` stopped the run on the
  first 429 and never retried.
- `reader.py` (0017) has never run in the cloud. TechDaily defines `ANTHROPIC_API_KEY`, but Claude Code reserves that
  name, so the session's shell sees it empty. The session also sets `ANTHROPIC_BASE_URL` to Claude Code's own
  endpoint, which the SDK would pick up.

## Decision
- `cloudstore._req` retries 429, 502–504 and network errors with exponential backoff and jitter (2 s, 4 s, 8 s …
  capped at 30 s), honouring a numeric `Retry-After` (with jitter, so worker threads don't wake together). A 500 is
  retried twice at most, since it may be a statement error. All retries share one wall-clock deadline per process
  (`RETRY_BUDGET`, 90 s from the first retry) and each attempt times out after 30 s, so a step still fits its ~150 s
  call and fails with "after N tries" rather than being killed. 401/403 fail at once. Every write is an upsert, a
  keyed delete or an R2 put, so a retry is safe; `migrate` passes `retry=False` because DDL is not. Parallel bulk
  statements drop from 6 to 3.
- `reader.py` reads its key from `MYREADER_ANTHROPIC_API_KEY` (then `ANTHROPIC_API_KEY`, for local runs) and passes
  it with `base_url=https://api.anthropic.com` explicitly. It never uses `ANTHROPIC_AUTH_TOKEN`, which in a session is
  Claude Code's own credential.

## Consequences
- Li renames the TechDaily env var `ANTHROPIC_API_KEY` to `MYREADER_ANTHROPIC_API_KEY` (same value; docs/setup.md).
  Until then `reader.py` keeps skipping and the digest uses the classify summaries.
- A throttle longer than the budget still stops the run, as the runbook requires; the message now says how many tries.
