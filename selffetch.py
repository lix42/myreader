#!/usr/bin/env python3
"""Self-hosted fetcher (docs/decisions/0012): read-only views of what the Worker in fetcher/ collected in D1.
It never writes to D1 and never fetches feeds itself.

  status            sources polled, HTTP outcomes, failing feeds, items collected
  compare [DAYS]    the fetcher vs Feedbin over the last DAYS (default 7): coverage of Feedbin's RSS entries,
                    entries only the fetcher has, and how much earlier or later it saw them.
                    Needs this run's data/entries.jsonl (pipeline.py fetch) and data/sources.json (sources.py sync).
"""
import json, statistics, sys
from datetime import datetime, timedelta, timezone
from typing import Any

from pipeline import P, jload, jl_read, canon, iso

NOW = datetime.now(timezone.utc)

def _cs():
    import cloudstore; return cloudstore

def _ago(s):
    if not s: return "never"
    h = (NOW - iso(s)).total_seconds() / 3600
    return f"{h:.0f}h ago" if h < 48 else f"{h / 24:.0f}d ago"

def cmd_status():
    q = _cs().query
    t = q("SELECT COUNT(*) AS n, SUM(errors = 0) AS ok, SUM(errors > 0) AS failing, SUM(next_fetch_at <= ?) AS due, "
          "SUM(fetches) AS fetches, SUM(not_modified) AS nm FROM fetch_state WHERE kind = 'rss'", [NOW.strftime("%Y-%m-%dT%H:%M:%SZ")])[0]
    if not t["n"]:
        print("fetcher: no fetch_state rows yet (not deployed, or the migration has not run)"); return
    print(f"fetcher: {t['n']} sources polled, {t['ok']} healthy, {t['failing']} failing, {t['due']} due now; "
          f"{t['fetches']} fetches, {t['nm'] or 0} answered 304")
    for r in q("SELECT last_http, COUNT(*) AS n FROM fetch_state WHERE kind = 'rss' GROUP BY last_http ORDER BY n DESC"):
        print(f"  last HTTP {r['last_http']}: {r['n']}")
    rl = q("SELECT COUNT(*) AS n, SUM(errors > 0) AS failing, MAX(last_ok_at) AS newest FROM fetch_state WHERE kind = 'release'")[0]
    if rl["n"]: print(f"  release feeds (0022): {rl['n']} repos, {rl['failing'] or 0} failing, last read {_ago(rl['newest'])}")
    day = (NOW - timedelta(days=1)).strftime("%Y-%m-%dT%H:%M:%SZ")
    i = q("SELECT COUNT(*) AS n, SUM(first_seen_at >= ? AND baseline = 0) AS day, MAX(first_seen_at) AS newest FROM fetched_items", [day])[0]
    print(f"  items stored {i['n']}, new in the last 24h {i['day'] or 0}, newest first seen {_ago(i['newest'])}")
    cmd_mail(q, day)
    bad = q("SELECT f.source_id, COALESCE(s.title, f.source_id) AS title, f.errors, f.last_http, f.last_error, f.last_ok_at FROM fetch_state f "
            "LEFT JOIN sources s ON s.source_id = f.source_id WHERE f.errors >= 3 ORDER BY f.errors DESC, s.title LIMIT 30")
    if bad:
        print("  failing 3+ times in a row:")
        for r in bad:
            print(f"    {r['errors']:>2}x  HTTP {r['last_http']:<3}  last ok {_ago(r['last_ok_at']):>9}  {r['title']}: {r['last_error']}")

def cmd_mail(q, day):
    """Newsletters received by email (0016): senders, issues, and sign-ups waiting for Li to confirm."""
    m = q("SELECT COUNT(*) AS senders, SUM(fetches) AS issues, MAX(last_fetch_at) AS newest FROM fetch_state WHERE kind = 'newsletter'")[0]
    if not m["senders"]:
        print("  email: nothing received yet"); return
    n = q("SELECT COUNT(*) AS n FROM fetched_items WHERE kind = 'newsletter' AND first_seen_at >= ?", [day])[0]["n"]
    print(f"  email: {m['senders']} senders, {m['issues']} issues received, {n} in the last 24h, newest {_ago(m['newest'])}")
    for r in q("SELECT meta FROM fetch_state WHERE kind = 'newsletter' AND meta LIKE '%\"confirm\"%'"):
        c = json.loads(r["meta"]); conf = c.get("confirm") or {}
        print(f"    confirm sign-up? {c.get('name') or c.get('sender')}: {conf.get('subject')} ({_ago(conf.get('at'))})")

def compare(feedbin_entries, sources, items, since):
    """Pure: Feedbin entries (pipeline's entries.jsonl rows) vs fetched_items rows, per registry source.
    -> {sources, feedbin, matched, only_self, lead_hours: [...], worst: [(title, matched, total)]}"""
    by_feed = {s["feedbin_feed_id"]: s for s in sources if s.get("feedbin_feed_id") and s.get("kind") == "rss"}
    polled = {it["source_id"] for it in items}
    fb: dict[str, dict[str, str]] = {}  # source_id -> {canon url: created_at}
    for e in feedbin_entries:
        s = by_feed.get(e.get("feed_id"))
        if not s or s["source_id"] not in polled: continue  # only feeds both sides read
        if (e.get("published") or e["created_at"]) < since: continue
        u = canon(e.get("url") or "")
        if u: fb.setdefault(s["source_id"], {})[u] = e["created_at"]
    mine: dict[str, dict[str, Any]] = {}
    for it in items:
        if (it.get("published") or it["first_seen_at"]) < since: continue
        u = canon(it.get("url") or "")
        if u: mine.setdefault(it["source_id"], {})[u] = it
    title = {s["source_id"]: s.get("title") for s in sources}
    out: dict[str, Any] = {"sources": len(fb), "feedbin": 0, "matched": 0, "only_self": 0, "lead_hours": [], "worst": []}
    for sid in set(fb) | set(mine):
        f, m = fb.get(sid, {}), mine.get(sid, {})
        hit = set(f) & set(m)
        out["feedbin"] += len(f); out["matched"] += len(hit); out["only_self"] += len(set(m) - set(f))
        for u in hit:
            if not m[u]["baseline"]:
                out["lead_hours"].append((iso(f[u]) - iso(m[u]["first_seen_at"])).total_seconds() / 3600)
        if f and len(hit) < len(f): out["worst"].append((title.get(sid) or sid, len(hit), len(f)))
    out["worst"].sort(key=lambda w: (w[1] / w[2], -w[2]))
    return out

def cmd_compare(days=7):
    since = (NOW - timedelta(days=days)).strftime("%Y-%m-%dT%H:%M:%SZ")
    entries = jl_read(P("entries.jsonl"))
    sources = jload(P("sources.json"), {}).get("sources", [])
    if not entries or not sources:
        raise SystemExit("compare: run `pipeline.py fetch` and `sources.py sync` first (data/entries.jsonl, data/sources.json)")
    items = _cs().query("SELECT source_id, url, published, first_seen_at, baseline FROM fetched_items WHERE first_seen_at >= ? OR published >= ?",
                        [since, since])
    r = compare(entries, sources, items, since)
    cov = r["matched"] / r["feedbin"] if r["feedbin"] else 0
    print(f"compare, last {days} days, {r['sources']} feeds read by both: the fetcher has {r['matched']} of Feedbin's "
          f"{r['feedbin']} entries ({cov:.0%}), plus {r['only_self']} Feedbin doesn't")
    if r["lead_hours"]:
        lh = sorted(r["lead_hours"])
        print(f"  first seen vs Feedbin: median {statistics.median(lh):+.1f} h (positive = fetcher earlier), "
              f"fetcher earlier on {sum(1 for x in lh if x > 0)} of {len(lh)}")
    for t, hit, tot in r["worst"][:15]:
        print(f"  missing {tot - hit} of {tot}: {t}")

if __name__ == "__main__":
    c, a = (sys.argv[1] if len(sys.argv) > 1 else ""), sys.argv[2:]
    if c == "status": cmd_status()
    elif c == "compare": cmd_compare(int(a[0]) if a else 7)
    else: print(__doc__)
