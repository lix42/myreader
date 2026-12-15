#!/usr/bin/env python3
"""Cloud state for myreader (docs/decisions/0009): Cloudflare D1 holds the pipeline state, R2 holds Markdown notes.
Both are reached through the Cloudflare REST API with a bearer token. Standard library only.

Token, in order: CLOUDFLARE_API_TOKEN env var, cloudflare.env next to this script (CLOUDFLARE_API_TOKEN=...),
else a placeholder that the cloud session's network proxy replaces with the saved secret. Never printed.
IDs (not secrets) live in cloud.json. MYREADER_D1_ID overrides the database id (tests).
"""
import json, os, random, time, urllib.error, urllib.parse, urllib.request
from concurrent.futures import ThreadPoolExecutor
from datetime import datetime, timezone

HERE = os.path.dirname(os.path.abspath(__file__))
CFG = json.load(open(os.path.join(HERE, "cloud.json")))
API = "https://api.cloudflare.com/client/v4/accounts/" + CFG["account_id"]
D1_ID = os.environ.get("MYREADER_D1_ID") or CFG["d1_database_id"]
MAX_PARAMS = 100  # D1 limit on bound parameters per statement
WORKERS = 3       # parallel statements for bulk writes (independent upserts/deletes)
RETRY_CODES = (429, 500, 502, 503, 504)  # 429 code 971 is Cloudflare's API throttle, also hit on shared egress IPs
RETRY_BUDGET = 100  # seconds of waiting per request before giving up; a step must fit about 150 s
_sleep = time.sleep  # tests replace it

def _token():
    t = os.environ.get("CLOUDFLARE_API_TOKEN")
    path = os.path.join(HERE, "cloudflare.env")
    if not t and os.path.exists(path):
        for line in open(path):
            k, _, v = line.strip().partition("=")
            if k.strip() == "CLOUDFLARE_API_TOKEN": t = v.strip().strip('"').strip("'")
    return t or "proxy-injected"

def _retry_wait(attempt, retry_after=None):
    """Seconds to wait before retry `attempt` (1-based): Retry-After when given, else exponential with jitter."""
    try:
        if retry_after is not None: return min(max(float(retry_after), 1.0), 60.0)
    except ValueError: pass
    return min(2.0 ** attempt, 30.0) * random.uniform(0.75, 1.25)

def _req(method, path, body=None, ctype="application/json", raw=False):
    data = body if isinstance(body, (bytes, type(None))) else json.dumps(body).encode()
    req = urllib.request.Request(API + path, data=data, method=method, headers={
        "Authorization": "Bearer " + _token(), "Content-Type": ctype, "User-Agent": "myreader/0.1"})
    waited, attempt = 0.0, 0
    while True:
        try:
            with urllib.request.urlopen(req, timeout=60) as r:
                out = r.read()
                return out if raw else json.loads(out)
        except urllib.error.HTTPError as e:
            if raw and e.code == 404: return None
            msg = e.read()[:400].decode(errors="replace")
            attempt += 1
            wait = _retry_wait(attempt, e.headers.get("Retry-After") if e.headers else None)
            if e.code in RETRY_CODES and waited + wait <= RETRY_BUDGET:
                _sleep(wait); waited += wait; continue
            hint = " (set CLOUDFLARE_API_TOKEN or cloudflare.env for local runs)" if e.code in (401, 403) else ""
            tries = f" after {attempt} tries" if attempt > 1 else ""
            raise SystemExit(f"Cloudflare HTTP {e.code} on {method} {path.split('?')[0]}{tries}{hint}: {msg}")

# ---------- D1 ----------
def query(sql, params=None):
    """One statement with params, or several ;-separated statements without. Returns the last result's rows."""
    body = {"sql": sql}
    if params: body["params"] = params
    r = _req("POST", f"/d1/database/{D1_ID}/query", body)
    if not r.get("success"): raise SystemExit(f"D1 error: {r.get('errors')}")
    return (r["result"][-1].get("results") or []) if r.get("result") else []

def insert_rows(table, cols, rows, upsert_keys):
    """Multi-row INSERT ... ON CONFLICT DO UPDATE, chunked under the bound-parameter limit."""
    if not rows: return 0
    per = max(1, MAX_PARAMS // len(cols))
    upd = ", ".join(f"{c}=excluded.{c}" for c in cols if c not in upsert_keys) or None
    def one(chunk):
        sql = (f"INSERT INTO {table} ({', '.join(cols)}) VALUES "
               + ", ".join("(" + ", ".join("?" * len(cols)) + ")" for _ in chunk)
               + f" ON CONFLICT ({', '.join(upsert_keys)}) DO " + (f"UPDATE SET {upd}" if upd else "NOTHING"))
        query(sql, [v for r in chunk for v in r])
    with ThreadPoolExecutor(WORKERS) as ex: list(ex.map(one, [rows[i:i + per] for i in range(0, len(rows), per)]))
    return len(rows)

def delete_rows(table, keys, key_rows):
    per = max(1, MAX_PARAMS // len(keys))
    def one(chunk):
        cond = " OR ".join("(" + " AND ".join(f"{k}=?" for k in keys) + ")" for _ in chunk)
        query(f"DELETE FROM {table} WHERE {cond}", [v for r in chunk for v in r])
    with ThreadPoolExecutor(WORKERS) as ex: list(ex.map(one, [key_rows[i:i + per] for i in range(0, len(key_rows), per)]))
    return len(key_rows)

def select_all(table, cols, order, page=1000):
    out, off = [], 0
    while True:
        rows = query(f"SELECT {', '.join(cols)} FROM {table} ORDER BY {order} LIMIT ? OFFSET ?", [page, off])
        out += rows; off += page
        if len(rows) < page: return out

def migrate(mdir=os.path.join(HERE, "migrations")):
    """Apply migrations/NNNN_*.sql in order, once each (recorded in schema_migrations)."""
    query("CREATE TABLE IF NOT EXISTS schema_migrations (version INTEGER PRIMARY KEY, name TEXT NOT NULL, applied_at TEXT NOT NULL)")
    done = {r["version"] for r in query("SELECT version FROM schema_migrations")}
    applied = []
    for f in sorted(os.listdir(mdir)):
        if not f.endswith(".sql"): continue
        v = int(f.split("_", 1)[0])
        if v in done: continue
        sql = "\n".join(l for l in open(os.path.join(mdir, f)) if not l.lstrip().startswith("--"))
        query(sql)
        query("INSERT INTO schema_migrations (version, name, applied_at) VALUES (?, ?, ?)",
              [v, f, datetime.now(timezone.utc).isoformat(timespec="seconds")])
        applied.append(f)
    return applied

# ---------- R2 (Markdown notes) ----------
def _obj(key, bucket=None): return f"/r2/buckets/{bucket or CFG['r2_bucket']}/objects/{urllib.parse.quote(key)}"

def r2_get(key, bucket=None):
    """Notes bucket by default; `bucket="mail"` reads the fetcher's newsletter bucket (0016), read-only."""
    b = _req("GET", _obj(key, CFG["mail_bucket"] if bucket == "mail" else None), raw=True)
    return None if b is None else b.decode("utf-8", "replace")

def r2_put(key, text, ctype="text/markdown; charset=utf-8"):
    _req("PUT", _obj(key), text.encode(), ctype=ctype, raw=True)
