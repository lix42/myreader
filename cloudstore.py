#!/usr/bin/env python3
"""Cloud state for myreader (docs/decisions/0009): Cloudflare D1 holds the pipeline state, R2 holds Markdown notes.
Both are reached through the Cloudflare REST API with a bearer token. Standard library only.

Token, in order: CLOUDFLARE_API_TOKEN env var, cloudflare.env next to this script (CLOUDFLARE_API_TOKEN=...),
else a placeholder that the cloud session's network proxy replaces with the saved secret. Never printed.
IDs (not secrets) live in cloud.json. MYREADER_D1_ID overrides the database id (tests).
"""
import http.client, json, math, os, random, time, urllib.error, urllib.parse, urllib.request
from concurrent.futures import ThreadPoolExecutor
from collections.abc import Sequence
from datetime import datetime, timezone
from typing import Any

HERE = os.path.dirname(os.path.abspath(__file__))
CFG = json.load(open(os.path.join(HERE, "cloud.json")))
API = "https://api.cloudflare.com/client/v4/accounts/" + CFG["account_id"]
D1_ID = os.environ.get("MYREADER_D1_ID") or CFG["d1_database_id"]
MAX_PARAMS = 100  # D1 limit on bound parameters per statement
WORKERS = 3       # parallel statements for bulk writes (independent upserts/deletes)
RETRY_CODES = (429, 502, 503, 504)  # 429 code 971 is Cloudflare's API throttle, also hit on shared egress IPs
RETRY_500 = 2       # a 500 may be a deterministic statement error, so only a couple of retries
RETRY_BUDGET = 90   # seconds from the first retry until this process stops retrying; a step must fit about 150 s
TIMEOUT = 30        # seconds per attempt
_sleep, _clock = time.sleep, time.monotonic  # tests replace them
_deadline: float | None = None     # set at the first retry of the process, shared by every request and worker thread

def _token() -> str:
    t = os.environ.get("CLOUDFLARE_API_TOKEN")
    path = os.path.join(HERE, "cloudflare.env")
    if not t and os.path.exists(path):
        for line in open(path):
            k, _, v = line.strip().partition("=")
            if k.strip() == "CLOUDFLARE_API_TOKEN": t = v.strip().strip('"').strip("'")
    return t or "proxy-injected"

def _retry_wait(attempt: int, retry_after: str | None = None) -> float:
    """Seconds to wait before retry `attempt` (1-based): Retry-After (plus jitter, so worker threads don't wake
    together) when it is a finite number of seconds, else exponential backoff with jitter."""
    try:
        v = float(retry_after) if retry_after is not None else math.nan
    except ValueError:
        v = math.nan
    if math.isfinite(v): return max(v, 1.0) * random.uniform(1.0, 1.2)
    return min(2.0 ** attempt, 30.0) * random.uniform(0.75, 1.25)

def _may_retry(wait: float) -> bool:
    """True (after sleeping `wait`) while the process-wide retry deadline allows it."""
    global _deadline
    if _deadline is None: _deadline = _clock() + RETRY_BUDGET
    if _clock() + wait > _deadline: return False
    _sleep(wait); return True

def _req(method: str, path: str, body: Any = None, ctype: str = "application/json", raw: bool = False, retry: bool = True) -> Any:
    """One API call. Retries throttling, 5xx and network errors with backoff (all writes are upserts, keyed deletes or
    R2 puts, so a repeat is safe); pass retry=False for statements that aren't (migrations)."""
    data = body if isinstance(body, (bytes, type(None))) else json.dumps(body).encode()
    req = urllib.request.Request(API + path, data=data, method=method, headers={
        "Authorization": "Bearer " + _token(), "Content-Type": ctype, "User-Agent": "myreader/0.1"})
    where = f"{method} {path.split('?')[0]}"
    attempt = 0
    while True:
        attempt += 1
        tries = f" after {attempt} tries" if attempt > 1 else ""
        try:
            with urllib.request.urlopen(req, timeout=TIMEOUT) as r:
                out = r.read()
                return out if raw else json.loads(out)
        except urllib.error.HTTPError as e:
            if raw and e.code == 404: return None
            msg = e.read()[:400].decode(errors="replace")
            again = e.code in RETRY_CODES or (e.code == 500 and attempt <= RETRY_500)
            if retry and again and _may_retry(_retry_wait(attempt, e.headers.get("Retry-After") if e.headers else None)):
                continue
            hint = " (set CLOUDFLARE_API_TOKEN or cloudflare.env for local runs)" if e.code in (401, 403) else ""
            raise SystemExit(f"Cloudflare HTTP {e.code} on {where}{tries}{hint}: {msg}")
        except (urllib.error.URLError, TimeoutError, ConnectionError, http.client.HTTPException) as e:
            if retry and _may_retry(_retry_wait(attempt)): continue
            raise SystemExit(f"Cloudflare network error on {where}{tries}: {type(e).__name__}")

# ---------- D1 ----------
def query(sql: str, params: Sequence[Any] | None = None, retry: bool = True) -> list[dict[str, Any]]:
    """One statement with params, or several ;-separated statements without. Returns the last result's rows."""
    body: dict[str, Any] = {"sql": sql}
    if params: body["params"] = params
    r = _req("POST", f"/d1/database/{D1_ID}/query", body, retry=retry)
    if not r.get("success"): raise SystemExit(f"D1 error: {r.get('errors')}")
    return (r["result"][-1].get("results") or []) if r.get("result") else []

def insert_rows(table: str, cols: Sequence[str], rows: Sequence[Sequence[Any]], upsert_keys: Sequence[str]) -> int:
    """Multi-row INSERT ... ON CONFLICT DO UPDATE, chunked under the bound-parameter limit."""
    if not rows: return 0
    per = max(1, MAX_PARAMS // len(cols))
    upd = ", ".join(f"{c}=excluded.{c}" for c in cols if c not in upsert_keys) or None
    def one(chunk: Sequence[Sequence[Any]]) -> None:
        sql = (f"INSERT INTO {table} ({', '.join(cols)}) VALUES "
               + ", ".join("(" + ", ".join("?" * len(cols)) + ")" for _ in chunk)
               + f" ON CONFLICT ({', '.join(upsert_keys)}) DO " + (f"UPDATE SET {upd}" if upd else "NOTHING"))
        query(sql, [v for r in chunk for v in r])
    with ThreadPoolExecutor(WORKERS) as ex: list(ex.map(one, [rows[i:i + per] for i in range(0, len(rows), per)]))
    return len(rows)

def delete_rows(table: str, keys: Sequence[str], key_rows: Sequence[Sequence[Any]]) -> int:
    per = max(1, MAX_PARAMS // len(keys))
    def one(chunk: Sequence[Sequence[Any]]) -> None:
        cond = " OR ".join("(" + " AND ".join(f"{k}=?" for k in keys) + ")" for _ in chunk)
        query(f"DELETE FROM {table} WHERE {cond}", [v for r in chunk for v in r])
    with ThreadPoolExecutor(WORKERS) as ex: list(ex.map(one, [key_rows[i:i + per] for i in range(0, len(key_rows), per)]))
    return len(key_rows)

def select_all(table: str, cols: Sequence[str], order: str, page: int = 1000) -> list[dict[str, Any]]:
    out: list[dict[str, Any]] = []; off = 0
    while True:
        rows = query(f"SELECT {', '.join(cols)} FROM {table} ORDER BY {order} LIMIT ? OFFSET ?", [page, off])
        out += rows; off += page
        if len(rows) < page: return out

def migrate(mdir: str = os.path.join(HERE, "migrations")) -> list[str]:
    """Apply migrations/NNNN_*.sql in order, once each (recorded in schema_migrations)."""
    query("CREATE TABLE IF NOT EXISTS schema_migrations (version INTEGER PRIMARY KEY, name TEXT NOT NULL, applied_at TEXT NOT NULL)")
    done = {r["version"] for r in query("SELECT version FROM schema_migrations")}
    applied = []
    for f in sorted(os.listdir(mdir)):
        if not f.endswith(".sql"): continue
        v = int(f.split("_", 1)[0])
        if v in done: continue
        sql = "\n".join(l for l in open(os.path.join(mdir, f)) if not l.lstrip().startswith("--"))
        query(sql, retry=False)  # DDL isn't safe to repeat if a lost response hid a commit
        query("INSERT INTO schema_migrations (version, name, applied_at) VALUES (?, ?, ?)",
              [v, f, datetime.now(timezone.utc).isoformat(timespec="seconds")])
        applied.append(f)
    return applied

# ---------- R2 (Markdown notes) ----------
def _obj(key: str, bucket: str | None = None) -> str: return f"/r2/buckets/{bucket or CFG['r2_bucket']}/objects/{urllib.parse.quote(key)}"

def r2_get(key: str, bucket: str | None = None) -> str | None:
    """Notes bucket by default; `bucket="mail"` reads the fetcher's newsletter bucket (0016), read-only."""
    b = _req("GET", _obj(key, CFG["mail_bucket"] if bucket == "mail" else None), raw=True)
    return None if b is None else b.decode("utf-8", "replace")

def r2_put(key: str, text: str, ctype: str = "text/markdown; charset=utf-8") -> None:
    _req("PUT", _obj(key), text.encode(), ctype=ctype, raw=True)
