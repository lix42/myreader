#!/usr/bin/env python3
"""Read-only Feedbin v2 fetcher. GET requests only.
Credentials: FEEDBIN_EMAIL / FEEDBIN_PASSWORD env vars, else feedbin.env next to this script (never printed).
Usage: feedbin_fetch.py meta | entries [days] | ids FILE
"""
import base64, json, os, re, sys, time, urllib.request, urllib.error
from datetime import datetime, timedelta, timezone
from typing import Any

HERE = os.path.dirname(os.path.abspath(__file__))
CACHE = os.path.join(HERE, "cache")
API = "https://api.feedbin.com/v2"

def creds() -> dict[str, str]:
    """FEEDBIN_EMAIL / FEEDBIN_PASSWORD from the environment first (cloud runs, CI), else feedbin.env next to
    this script (local runs). Values are never printed."""
    env = {k: os.environ[k] for k in ("FEEDBIN_EMAIL", "FEEDBIN_PASSWORD") if os.environ.get(k)}
    path = os.path.join(HERE, "feedbin.env")
    if len(env) < 2 and os.path.exists(path):
        for line in open(path):
            if "=" in line and not line.lstrip().startswith("#"):
                k, v = line.rstrip("\n").split("=", 1)
                env.setdefault(k.strip(), v.strip().strip('"').strip("'"))
    missing = [k for k in ("FEEDBIN_EMAIL", "FEEDBIN_PASSWORD") if not env.get(k)]
    if missing:
        raise SystemExit("Feedbin credentials missing: set " + " and ".join(missing)
                         + " in the environment or in feedbin.env")
    tok = base64.b64encode(f"{env['FEEDBIN_EMAIL']}:{env['FEEDBIN_PASSWORD']}".encode()).decode()
    return {"Authorization": "Basic " + tok, "User-Agent": "li-news-routine/0.1"}

H = creds()

def get(url: str) -> tuple[Any, str, int]:
    if not url.startswith("http"):
        url = API + url
    for attempt in range(4):
        req = urllib.request.Request(url, headers=H, method="GET")
        try:
            with urllib.request.urlopen(req, timeout=30) as r:
                body = r.read()
                link = r.headers.get("Link") or r.headers.get("Links", "")  # Feedbin uses non-standard "Links"
                return (json.loads(body) if body else None), link, r.status
        except urllib.error.HTTPError as e:
            if e.code in (429, 500, 502, 503) and attempt < 3:
                time.sleep(2 * (attempt + 1)); continue
            if e.code == 404:
                return None, "", 404
            raise SystemExit(f"HTTP {e.code} on {url.split('?')[0]}")
    raise AssertionError("unreachable: the last attempt returns or raises")

def next_link(link: str | None) -> str | None:
    m = re.search(r'<([^>]+)>;\s*rel="next"', link or "")
    return m.group(1) if m else None

def save(name: str, data: Any) -> None:
    with open(os.path.join(CACHE, name), "w") as f:
        json.dump(data, f)
    print(f"{name}: {len(data) if hasattr(data,'__len__') else 'ok'}")

def meta() -> None:
    _, _, st = get("/authentication.json"); print("auth", st)
    for name, path in [("subscriptions", "/subscriptions.json?mode=extended"),
                       ("taggings", "/taggings.json"),
                       ("saved_searches", "/saved_searches.json"),
                       ("starred_ids", "/starred_entries.json"),
                       ("unread_ids", "/unread_entries.json"),
                       ("recently_read_ids", "/recently_read_entries.json")]:
        data, _, _ = get(path); save(name + ".json", data or [])

def entries(days: int = 60, budget: float = 160) -> None:
    t0 = time.time()
    state_f = os.path.join(CACHE, "entries_state.json")
    out_f = os.path.join(CACHE, "entries.jsonl")
    st: dict[str, Any] = json.load(open(state_f)) if os.path.exists(state_f) else {}
    if st and not st.get("done"):
        pass
    else:
        since = (datetime.now(timezone.utc) - timedelta(days=days)).strftime("%Y-%m-%dT%H:%M:%S.000000Z")
        st = {"next": f"{API}/entries.json?per_page=100&since={since}", "count": 0, "done": False}
        open(out_f, "w").close()
    while st["next"] and time.time() - t0 < budget:
        data, link, _ = get(st["next"])
        with open(out_f, "a") as f:
            for e in data or []:
                f.write(json.dumps(e) + "\n")
        st["count"] += len(data or [])
        st["next"] = next_link(link)
        json.dump(st, open(state_f, "w"))
    st["done"] = st["next"] is None
    json.dump(st, open(state_f, "w"))
    print("entries", st["count"], "done" if st["done"] else "more pages remain")

def by_ids(idfile: str, outname: str) -> None:
    ids = json.load(open(os.path.join(CACHE, idfile)))
    have = set()
    p = os.path.join(CACHE, "entries.jsonl")
    if os.path.exists(p):
        have = {json.loads(l)["id"] for l in open(p)}
    want = [i for i in ids if i not in have]
    out: list[dict] = []
    for i in range(0, len(want), 100):
        data, _, _ = get("/entries.json?ids=" + ",".join(map(str, want[i:i+100])))
        out.extend(data or [])
    save(outname, out)

if __name__ == "__main__":
    cmd = sys.argv[1]
    if cmd == "meta": meta()
    elif cmd == "entries": entries(int(sys.argv[2]) if len(sys.argv) > 2 else 60)
    elif cmd == "ids": by_ids(sys.argv[2], sys.argv[3])
