#!/usr/bin/env python3
"""Self-hosted fetcher (docs/decisions/0012, 0023): reads what the Worker in fetcher/ collected in D1 and R2.
It never writes to either and never fetches feeds itself.

  status            sources polled, HTTP outcomes, failing feeds, items collected
  compare [DAYS]    the fetcher vs Feedbin over the last DAYS (default 7): coverage of Feedbin's RSS entries,
                    entries only the fetcher has, and how much earlier or later it saw them.
                    Needs this run's data/entries.jsonl (pipeline.py fetch) and data/sources.json (sources.py sync).
  pull              the fetcher's RSS posts and newsletter issues -> data/entries_self.json, in Feedbin's entry shape,
                    for extract and dry-run (0023)
  dry-run           after finalize: what today's digest would have lost or gained had it read RSS and newsletters from
                    the fetcher (0023). Writes data/runs/<date>/dryrun.json and keeps a history in state.json (D1 kv)
"""
import json, os, statistics, sys
from concurrent.futures import ThreadPoolExecutor
from collections.abc import Callable, Container, Iterable, Mapping
from datetime import datetime, timedelta, timezone
from types import ModuleType
from typing import Any

import pipeline as pl
from pipeline import P, Row, Story, TODAY, jload, jl_read, jsave, canon, iso

NOW = datetime.now(timezone.utc)

def _cs() -> ModuleType:
    import cloudstore; return cloudstore

def _ago(s: str | None) -> str:
    if not s: return "never"
    h = (NOW - iso(s)).total_seconds() / 3600
    return f"{h:.0f}h ago" if h < 48 else f"{h / 24:.0f}d ago"

# Feeds the Worker skips (0002): their old fetch_state rows would count as due, or as failing, forever.
NOT_IGNORED = "source_id NOT IN (SELECT source_id FROM sources WHERE tier = 'ignore')"

def cmd_status() -> None:
    q = _cs().query
    t = q("SELECT COUNT(*) AS n, SUM(errors = 0) AS ok, SUM(errors > 0) AS failing, SUM(next_fetch_at <= ?) AS due, "
          f"SUM(fetches) AS fetches, SUM(not_modified) AS nm FROM fetch_state WHERE kind = 'rss' AND {NOT_IGNORED}", [NOW.strftime("%Y-%m-%dT%H:%M:%SZ")])[0]
    if not t["n"]:
        print("fetcher: no fetch_state rows yet (not deployed, or the migration has not run)"); return
    print(f"fetcher: {t['n']} sources polled, {t['ok']} healthy, {t['failing']} failing, {t['due']} due now; "
          f"{t['fetches']} fetches, {t['nm'] or 0} answered 304")
    for r in q(f"SELECT last_http, COUNT(*) AS n FROM fetch_state WHERE kind = 'rss' AND {NOT_IGNORED} GROUP BY last_http ORDER BY n DESC"):
        print(f"  last HTTP {r['last_http']}: {r['n']}")
    rl = q("SELECT COUNT(*) AS n, SUM(errors > 0) AS failing, MAX(last_ok_at) AS newest FROM fetch_state WHERE kind = 'release'")[0]
    if rl["n"]: print(f"  release feeds (0022): {rl['n']} repos, {rl['failing'] or 0} failing, last read {_ago(rl['newest'])}")
    day = (NOW - timedelta(days=1)).strftime("%Y-%m-%dT%H:%M:%SZ")
    i = q("SELECT COUNT(*) AS n, SUM(first_seen_at >= ? AND baseline = 0) AS day, MAX(first_seen_at) AS newest FROM fetched_items", [day])[0]
    print(f"  items stored {i['n']}, new in the last 24h {i['day'] or 0}, newest first seen {_ago(i['newest'])}")
    cmd_mail(q, day)
    bad = q("SELECT f.source_id, COALESCE(s.title, f.source_id) AS title, f.errors, f.last_http, f.last_error, f.last_ok_at FROM fetch_state f "
            f"LEFT JOIN sources s ON s.source_id = f.source_id WHERE f.errors >= 3 AND f.{NOT_IGNORED} ORDER BY f.errors DESC, s.title LIMIT 30")
    if bad:
        print("  failing 3+ times in a row:")
        for r in bad:
            print(f"    {r['errors']:>2}x  HTTP {r['last_http']:<3}  last ok {_ago(r['last_ok_at']):>9}  {r['title']}: {r['last_error']}")

def cmd_mail(q: Callable[..., list[Row]], day: str) -> None:
    """Newsletters received by email (0016): senders, issues, and sign-ups waiting for Li to confirm."""
    m = q("SELECT COUNT(*) AS senders, SUM(fetches) AS issues, MAX(last_fetch_at) AS newest FROM fetch_state WHERE kind = 'newsletter'")[0]
    if not m["senders"]:
        print("  email: nothing received yet"); return
    n = q("SELECT COUNT(*) AS n FROM fetched_items WHERE kind = 'newsletter' AND first_seen_at >= ?", [day])[0]["n"]
    print(f"  email: {m['senders']} senders, {m['issues']} issues received, {n} in the last 24h, newest {_ago(m['newest'])}")
    for r in q("SELECT meta FROM fetch_state WHERE kind = 'newsletter' AND meta LIKE '%\"confirm\"%'"):
        c = json.loads(r["meta"]); conf = c.get("confirm") or {}
        print(f"    confirm sign-up? {c.get('name') or c.get('sender')}: {conf.get('subject')} ({_ago(conf.get('at'))})")

def compare(feedbin_entries: Iterable[Row], sources: Iterable[Row], items: Iterable[Row], since: str) -> Row:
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

def cmd_compare(days: int = 7) -> None:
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

# ---------- reading from the fetcher (0023) ----------
def rss_entry(it: Row) -> Row:
    """A fetched_items RSS row -> an entry in Feedbin's shape. There is no content: D1 only holds the snippet (0012)."""
    return {"id": it["item_id"], "feed_id": it["source_id"], "url": it.get("url"), "title": it.get("title") or "",
            "summary": it.get("snippet") or "", "content": "", "published": it.get("published"), "created_at": it["first_seen_at"]}

def to_entries(rows: Iterable[Row], bodies: Mapping[str, str | None], confirms: Container[str | None]) -> tuple[list[Row], list[str]]:
    """fetched_items rows joined to their source (feed, channel) -> (entries, titles of issues whose HTML is missing).
    Sign-up confirmations (`confirms`: item ids) are left out: extract must never queue their links. Pure."""
    out, missing = [], []
    for it in rows:
        if it["kind"] == "newsletter":
            if it["item_id"] in confirms: continue
            if not bodies.get(it["item_id"]): missing.append(it.get("title") or it["item_id"]); continue
            e = pl.self_issue_entry(it, bodies[it["item_id"]])
        else:
            e = rss_entry(it)
        e["feed"] = it.get("feed") or it.get("author") or "?"
        e["self_only"] = it["kind"] == "rss" and it.get("channel") == "self"
        out.append(e)
    return out, missing

def cmd_pull() -> None:
    cs = _cs()
    since = (NOW - timedelta(days=pl.TH["window_days"])).strftime("%Y-%m-%dT%H:%M:%SZ")
    # baseline = 1: undated items already in a feed on its first fetch, so not news
    rows = cs.query("SELECT i.item_id, i.source_id, i.kind, i.url, i.title, i.author, i.snippet, i.published, i.first_seen_at, "
                    "s.title AS feed, s.channel FROM fetched_items i LEFT JOIN sources s ON s.source_id = i.source_id "
                    "WHERE i.kind IN ('rss', 'newsletter') AND i.baseline = 0 AND COALESCE(i.published, i.first_seen_at) >= ? "
                    "AND COALESCE(s.status, '') <> 'unsubscribed' ORDER BY i.first_seen_at, i.item_id", [since])
    metas = cs.query("SELECT meta FROM fetch_state WHERE kind = 'newsletter' AND meta LIKE '%\"confirm\"%'")
    confirms = {(json.loads(m["meta"]).get("confirm") or {}).get("item_id") for m in metas}
    news = [r for r in rows if r["kind"] == "newsletter" and r["item_id"] not in confirms]
    with ThreadPoolExecutor(4) as ex:
        got = ex.map(lambda r: cs.r2_get(f"mail/{r['first_seen_at'][:10]}/{r['item_id']}.html", bucket="mail"), news)
        bodies = {r["item_id"]: b for r, b in zip(news, got)}
    entries, missing = to_entries(rows, bodies, confirms)
    jsave(P(pl.SELF_ENTRIES), {"pulled_at": NOW.isoformat(), "entries": entries})
    n = sum(1 for e in entries if pl.is_newsletter_entry(e)); own = sum(1 for e in entries if e["self_only"])
    print(f"pull: {len(entries) - n} RSS posts ({own} from sources only our fetcher follows) and {n} newsletter issues"
          + (f"; issue HTML missing in R2: {', '.join(missing)}" if missing else ""))

def missing_issues(feedbin: Iterable[tuple[Row, str]], mine: Iterable[Row]) -> list[str]:
    """Issues Feedbin has from senders that already reach our address, but the fetcher doesn't: those sent after the
    sender's first issue here. Pure; `feedbin` is [(entry, feed title)]."""
    have: set[tuple] = set(); first: dict[str, str] = {}
    for e in mine:
        if not pl.is_newsletter_entry(e): continue
        k = pl._issue_key(e["feed"], e.get("title")); have.add(k); first.setdefault(k[0], e["created_at"])
        first[k[0]] = min(first[k[0]], e["created_at"])
    out: dict[tuple, str] = {}
    for e, f in feedbin:
        k = pl._issue_key(f, e.get("title"))
        if pl.is_newsletter_entry(e) and k not in have and k[0] in first and iso(e["created_at"]) > iso(first[k[0]]):
            out[k] = f"{f}: {e.get('title')}"
    return list(out.values())

NOT_FETCHED = "not in the fetcher"
def dry_diff(cards: list[Row], live: Container[str], mine_all: Iterable[Story], mine_picked: list[Story]) -> Row:
    """Today's digest cards against a run that reads from the fetcher. Pure. `cards` are [{id, title, url, ids}] with
    every story id merged into the card; `live` the ids of all stories of the real run; `mine_all` / `mine_picked` the
    fetcher run's stories and candidates. A card is kept if any of its stories would still have been classified."""
    allm, picked = {s["id"] for s in mine_all}, {s["id"] for s in mine_picked}
    lost = [dict({k: c[k] for k in ("id", "title", "url")}, why="ranked too low" if allm & set(c["ids"]) else NOT_FETCHED)
            for c in cards if not picked & set(c["ids"])]
    new = [{"id": s["id"], "title": s["titles"][0] if s["titles"] else s["url"], "url": s["url"]} for s in mine_picked if s["id"] not in live]
    return {"cards": len(cards), "kept": len(cards) - len(lost), "lost": lost, "new": new}

def note_arrivals(history: dict[str, Row], ids: Container[str], today: str) -> dict[str, Row]:
    """Cards an earlier dry run lost whose story the fetcher has by now were late, not missed: mark them `arrived`."""
    for day, h in history.items():
        for c in h["lost"]:
            if day < today and c["why"] == NOT_FETCHED and not c.get("arrived") and c["id"] in ids: c["arrived"] = today
    return history

DRY_RUN_DAYS = 21  # history kept in state.json
def cmd_dry_run() -> None:
    if all(pl.SIG.get("read_from", {}).get(k) == "self" for k in ("rss", "newsletter")):
        print("dry-run: the digest already reads from the fetcher, nothing to compare"); return
    mine = pl.self_entries()
    if mine is None: raise SystemExit("dry-run: no fetcher entries from this run; run `selffetch.py pull` first")
    run = P("runs", TODAY)
    digest = jload(os.path.join(run, "digest.json"), None)
    if digest is None: raise SystemExit("dry-run: no digest for today; run it after `pipeline.py finalize`")
    feedbin = pl.feedbin_entries()
    items, left = pl.extract_items(pl.select_entries(feedbin, mine, {"rss": "self", "newsletter": "self"}), budget=90)
    stories = pl.build_stories(items)
    picked = pl.pick_candidates(stories, jload(P("story_state.json"), {}))
    merged = {r["story_id"]: r["merged"] for r in jl_read(P("stories.jsonl")) if r.get("run") == TODAY}
    cards = [{"id": c["id"], "title": c["title"], "url": c["url"], "ids": merged.get(c["id"], [c["id"]])}
             for s in digest["sections"] for c in s["stories"]]
    live = {s["id"] for s in jload(os.path.join(run, "all_stories.json"), [])}
    d = dry_diff(cards, live, stories, picked)
    d["missing_issues"] = missing_issues(feedbin, mine)
    jsave(os.path.join(run, "dryrun.json"), d)
    st = jload(P("state.json"), {})
    hist = note_arrivals(st.get("dry_run", {}), {s["id"] for s in stories}, TODAY)
    hist[TODAY] = {"cards": d["cards"], "kept": d["kept"], "lost": d["lost"], "new": len(d["new"]), "missing_issues": d["missing_issues"]}
    st["dry_run"] = dict(sorted(hist.items())[-DRY_RUN_DAYS:]); jsave(P("state.json"), st)
    print(f"dry-run: reading from our fetcher would have kept {d['kept']} of today's {d['cards']} cards; "
          f"{len(d['new'])} candidates Feedbin doesn't have" + (f"; {left} links unresolved, re-run dry-run" if left else ""))
    for c in d["lost"]: print(f"  lost ({c['why']}): {c['title']}  {c['url']}")
    for c in d["new"][:10]: print(f"  only ours: {c['title']}  {c['url']}")
    for t in d["missing_issues"]: print(f"  newsletter issue not received: {t}")
    days = list(st["dry_run"].values()); lost = [c for h in days for c in h["lost"]]
    print(f"  so far, {len(days)} runs: {sum(h['kept'] for h in days)} of {sum(h['cards'] for h in days)} cards kept, "
          f"{len(lost)} lost, of which {sum(1 for c in lost if c.get('arrived'))} arrived a later day")

if __name__ == "__main__":
    c, a = (sys.argv[1] if len(sys.argv) > 1 else ""), sys.argv[2:]
    if c == "status": cmd_status()
    elif c == "compare": cmd_compare(int(a[0]) if a else 7)
    elif c == "pull": cmd_pull()
    elif c == "dry-run": cmd_dry_run()
    else: print(__doc__)
