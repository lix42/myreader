#!/usr/bin/env python3
import json, collections, re, os
from datetime import datetime, timezone
from typing import Any
C = os.path.join(os.path.dirname(os.path.abspath(__file__)), "cache")
L = lambda n: json.load(open(os.path.join(C, n)))
subs = L("subscriptions.json"); tg = L("taggings.json")
starred = set(L("starred_ids.json")); unread = set(L("unread_ids.json")); rr = set(L("recently_read_ids.json"))
ents = {}
for l in open(os.path.join(C, "entries.jsonl")):
    e = json.loads(l); ents[e["id"]] = e
st_entries = L("starred_entries.json") + [ents[i] for i in starred if i in ents]
rr_entries = L("recently_read_entries.json") + [ents[i] for i in rr if i in ents]
sub_by_feed = {s["feed_id"]: s for s in subs}
tags = collections.defaultdict(list)
for t in tg: tags[t["feed_id"]].append(t["name"])
def is_nl(e: dict[str, Any]) -> bool: return "newsletters.feedbinusercontent.com" in (e.get("url") or "")
per: collections.defaultdict[Any, dict[str, Any]] = collections.defaultdict(lambda: {"n": 0, "read": 0, "star": 0, "nl": 0, "last": ""})
for e in ents.values():
    p = per[e["feed_id"]]; p["n"] += 1; p["read"] += e["id"] not in unread; p["star"] += e["id"] in starred
    p["nl"] += is_nl(e); p["last"] = max(p["last"], e["published"] or e["created_at"])
rows = []
for fid, p in per.items():
    s = sub_by_feed.get(fid, {})
    rows.append({"feed_id": fid, "title": s.get("title", "?"), "site": s.get("site_url"), "tags": tags.get(fid, []),
                 "newsletter": p["nl"] > 0, "n60": p["n"], "read": p["read"], "starred": p["star"], "last": p["last"][:10]})
rows.sort(key=lambda r: -r["n60"])
starred_feeds = collections.Counter(e["feed_id"] for e in st_entries)
star_year = collections.Counter((e.get("published") or "")[:4] for e in st_entries)
out = {
  "subs": len(subs), "active_feeds_60d": len(per), "entries_60d": len(ents),
  "newsletter_entries_60d": sum(is_nl(e) for e in ents.values()),
  "read_60d": sum(e["id"] not in unread for e in ents.values()),
  "unread_total": len(unread), "starred_total": len(starred),
  "tag_counts": collections.Counter(t["name"] for t in tg).most_common(),
  "active_by_tag": collections.Counter(t for r in rows for t in (r["tags"] or ["(untagged)"])).most_common(),
  "feeds": rows,
  "starred_by_year": sorted(star_year.items()),
  "starred_top_feeds": [(sub_by_feed.get(f, {}).get("title", f"(unsubscribed {f})"), c) for f, c in starred_feeds.most_common(25)],
  "starred_titles": sorted([((e.get("published") or "")[:10], e.get("title") or "", sub_by_feed.get(int(e["feed_id"]), {}).get("title", "?")) for e in st_entries], reverse=True),
  "recent_read_titles": sorted([((e.get("published") or "")[:10], e.get("title") or "", sub_by_feed.get(int(e["feed_id"]), {}).get("title", "?")) for e in rr_entries], reverse=True),
}
json.dump(out, open(os.path.join(C, "analysis.json"), "w"), indent=1)
print({k: v for k, v in out.items() if not isinstance(v, list)}); print(out["tag_counts"]); print(out["active_by_tag"])
