#!/usr/bin/env python3
"""FE demo ideas (docs/decisions/0018): web APIs and platform features from the digest that could become a small live
demo. The table is `demo_ideas` in D1; the digest page shows it from the `demo_ideas/all` doc in its own database.

  add FILE             append the run's new ideas (a JSON list, RUNBOOK 7b). Ideas whose source URL is already in the
                       table are skipped, so a re-run adds nothing. Writes the page doc (see export).
  import-md [FILE]     backfill from the old Markdown backlog (default data/notes/demo-ideas.md, from notes-pull).
                       Idempotent: ideas already in the table are left as they are.
  status IDEA_ID STATUS [--note TEXT]
                       set an idea's status: idea | planned | built | dropped (rows are never deleted)
  list [--all]         print the table as Markdown (without --all, dropped ideas are left out)
  export [OUT]         the page doc {updated_at, ideas: [...]} -> OUT (default data/demo_ideas.json), for db_write
                       at `demo_ideas/all` (RUNBOOK 8)

An idea in FILE: {feature, url, source_title?, via?, digest_date?, story_id?, why?, demo_angle?, note?, added_via?}.
Facts in `why` come from the story's title, snippets or article summary only.
"""
import hashlib, json, os, re, sys
from collections.abc import Sequence
from datetime import datetime, timezone
from types import ModuleType
from typing import Any

from pipeline import P, Row, jsave, canon

COLS = ["idea_id", "feature", "url", "source_title", "via", "digest_date", "story_id", "why", "demo_angle", "status",
        "note", "added_via", "added_at", "updated_at"]
STATUSES = ("idea", "planned", "built", "dropped")
ADDED_VIA = ("run", "li", "backfill")
PAGE_FIELDS = ["idea_id", "feature", "url", "source_title", "via", "digest_date", "story_id", "why", "demo_angle",
               "status", "note", "added_at"]
EXPORT = P("demo_ideas.json")

def now_iso() -> str: return datetime.now(timezone.utc).isoformat(timespec="seconds")
def key_url(u: str | None) -> str: return canon(u or "") or (u or "").strip()
def idea_id(url: str) -> str: return "i_" + hashlib.sha1(key_url(url).encode()).hexdigest()[:10]

def normalize(d: Row, added_via: str, now: str) -> Row:
    """An idea from the run, Li or the backfill -> a full row. Raises ValueError on a missing feature or URL."""
    feature, url = (d.get("feature") or "").strip(), key_url(d.get("url"))
    if not feature or not url: raise ValueError(f"an idea needs a feature and a url: {d!r}")
    status = (d.get("status") or "idea").strip()
    if status not in STATUSES: raise ValueError(f"unknown status {status!r} (one of {', '.join(STATUSES)})")
    via = d.get("added_via") or added_via
    if via not in ADDED_VIA: raise ValueError(f"unknown added_via {via!r}")
    s = lambda k: (str(d[k]).strip() or None) if d.get(k) is not None else None
    return {"idea_id": idea_id(url), "feature": feature, "url": url, "source_title": s("source_title"), "via": s("via"),
            "digest_date": s("digest_date"), "story_id": s("story_id"), "why": s("why"), "demo_angle": s("demo_angle"),
            "status": status, "note": s("note"), "added_via": via, "added_at": d.get("added_at") or now, "updated_at": now}

def new_only(rows: Sequence[Row], known_urls: set[str]) -> list[Row]:
    """Drop ideas whose URL is already known (in the table or earlier in the same list)."""
    seen = set(known_urls); out: list[Row] = []
    for r in rows:
        if r["url"] in seen: continue
        seen.add(r["url"]); out.append(r)
    return out

# ---------- the old Markdown backlog (0009 note) ----------
SOURCE = re.compile(r"^\[(?P<title>.+?)\]\((?P<url>[^)\s]+)\)(?:,? via (?P<via>.+?))?"
                    r"(?: \(digest (?P<date>\d{4}-\d\d-\d\d)(?:, story `(?P<story>[0-9a-f]+)`)?\))?\s*$")
STATUS = re.compile(r"^(?P<status>[a-z]+)(?: \((?P<note>.+)\))?\s*$")

def parse_md(text: str) -> list[Row]:
    """`### feature` headings with `- Source:`, `- Why:`, `- Demo angle:`, `- Status:` bullets -> idea dicts.
    Unknown bullets are kept in `note`; an entry without a parseable source link is skipped with a warning."""
    out: list[Row] = []; cur: Row | None = None
    def flush() -> None:
        if cur is None: return
        if cur.get("url"): out.append(cur)
        else: print(f"import-md: skipped {cur['feature']!r} (no source link)", file=sys.stderr)
    for line in text.splitlines():
        if line.startswith("### "):
            flush(); cur = {"feature": line[4:].strip()}; continue
        if cur is None or not line.startswith("- ") or ":" not in line: continue
        label, _, val = line[2:].partition(":"); label, val = label.strip().lower(), val.strip()
        if label == "source":
            m = SOURCE.match(val)
            if m: cur.update(source_title=m["title"], url=m["url"], via=m["via"], digest_date=m["date"], story_id=m["story"])
        elif label == "why": cur["why"] = val
        elif label == "demo angle": cur["demo_angle"] = val
        elif label == "status":
            m = STATUS.match(val)
            if m and m["status"] in STATUSES: cur["status"], cur["note"] = m["status"], m["note"]
            else: cur["note"] = val
        else: cur["note"] = "; ".join(x for x in (cur.get("note"), f"{label}: {val}") if x)
    flush()
    return out

# ---------- output ----------
def sort_rows(rows: list[Row]) -> list[Row]:
    return sorted(rows, key=lambda r: (r.get("digest_date") or "", r.get("added_at") or ""), reverse=True)

def page_doc(rows: list[Row], now: str) -> Row:
    return {"updated_at": now, "ideas": [{k: r.get(k) for k in PAGE_FIELDS} for r in sort_rows(rows)]}

def md_table(rows: list[Row]) -> str:
    cell = lambda s: (s or "").replace("|", "\\|").replace("\n", " ")
    lines = ["| Id | Date | Feature | Status | Source |", "| --- | --- | --- | --- | --- |"]
    for r in sort_rows(rows):
        status = r["status"] + (f" ({r['note']})" if r.get("note") else "")
        lines.append(f"| {r['idea_id']} | {r.get('digest_date') or ''} | {cell(r['feature'])} | {cell(status)} | "
                     f"[{cell(r.get('source_title') or r['url'])}]({r['url']}) |")
    return "\n".join(lines)

# ---------- D1 ----------
def _cs() -> ModuleType:
    import cloudstore
    return cloudstore

def load_all(cs: Any) -> list[Row]: return cs.select_all("demo_ideas", COLS, "idea_id")

def insert_new(cs: Any, rows: list[Row]) -> int:
    """Insert-only (ON CONFLICT DO NOTHING): an idea already in the table keeps its row, status included.
    cloudstore.insert_rows would update every non-key column on conflict instead."""
    if not rows: return 0
    per = max(1, cs.MAX_PARAMS // len(COLS))
    for i in range(0, len(rows), per):
        chunk = rows[i:i + per]
        cs.query(f"INSERT INTO demo_ideas ({', '.join(COLS)}) VALUES "
                 + ", ".join("(" + ", ".join("?" * len(COLS)) + ")" for _ in chunk) + " ON CONFLICT DO NOTHING",
                 [r[c] for r in chunk for c in COLS])
    return len(rows)

def _add(items: list[Row], added_via: str) -> list[Row]:
    cs = _cs(); now = now_iso()
    rows = [normalize(d, added_via, now) for d in items]
    have = load_all(cs)
    fresh = new_only(rows, {r["url"] for r in have})
    insert_new(cs, fresh)
    return have + fresh

def cmd_add(path: str) -> None:
    items = json.load(open(path))
    if not isinstance(items, list): sys.exit("add: FILE must hold a JSON list of ideas")
    before = len(load_all(_cs()))
    rows = _add(items, "run")
    print(f"ideas add: {len(rows) - before} new of {len(items)} ({len(rows)} in the table)")
    _export(rows)

def cmd_import_md(path: str = "") -> None:
    path = path or P("notes", "demo-ideas.md")
    if not os.path.exists(path): sys.exit(f"import-md: {path} not found (run `pipeline.py notes-pull` first)")
    items = parse_md(open(path).read())
    before = len(load_all(_cs()))
    rows = _add(items, "backfill")
    print(f"ideas import-md: {len(items)} parsed, {len(rows) - before} new ({len(rows)} in the table)")
    _export(rows)

def cmd_status(iid: str, status: str, note: str | None = None) -> None:
    if status not in STATUSES: sys.exit(f"status: one of {', '.join(STATUSES)}")
    cs = _cs()
    if not cs.query("SELECT idea_id FROM demo_ideas WHERE idea_id = ?", [iid]): sys.exit(f"status: no idea {iid}")
    if note is None: cs.query("UPDATE demo_ideas SET status = ?, updated_at = ? WHERE idea_id = ?", [status, now_iso(), iid])
    else: cs.query("UPDATE demo_ideas SET status = ?, note = ?, updated_at = ? WHERE idea_id = ?", [status, note, now_iso(), iid])
    print(f"ideas status: {iid} -> {status}")
    _export(load_all(cs))

def cmd_list(show_all: bool = False) -> None:
    rows = load_all(_cs())
    print(md_table(rows if show_all else [r for r in rows if r["status"] != "dropped"]))

def _export(rows: list[Row], out: str = "") -> None:
    out = out or EXPORT
    jsave(out, page_doc(rows, now_iso()))
    print(f"ideas export: {len(rows)} ideas -> {os.path.relpath(out)} (publish it at demo_ideas/all)")

def cmd_export(out: str = "") -> None: _export(load_all(_cs()), out)

if __name__ == "__main__":
    c, a = (sys.argv[1] if len(sys.argv) > 1 else ""), sys.argv[2:]
    if c == "add" and a: cmd_add(a[0])
    elif c == "import-md": cmd_import_md(a[0] if a else "")
    elif c == "status" and len(a) >= 2:
        cmd_status(a[0], a[1], a[a.index("--note") + 1] if "--note" in a and a.index("--note") + 1 < len(a) else None)
    elif c == "list": cmd_list("--all" in a)
    elif c == "export": cmd_export(a[0] if a else "")
    else: print(__doc__)
