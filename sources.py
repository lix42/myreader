#!/usr/bin/env python3
"""Source registry (docs/decisions/0011): the RSS feeds and newsletters we collect, whether each is still live and how
often it posts, and new sources that Li's feedback points to. The registry is in D1 (`sources`, `source_suggestions`).
data/sources.json and data/source_suggestions.json are local copies that extract and finalize read.

  sync                 Feedbin subscriptions -> sources (new, renamed, removed); last entry from the run's window; an
                       activity check (Feedbin per-feed entries) for sources not checked for a week. After `fetch`.
  suggest              liked/opened stories whose origin no source covers -> feed discovery -> source_suggestions.
                       After `extract` and `sync-votes`. Never subscribes.
  status [LIST]        registry summary. LIST: active|slow|dormant|dead|unchecked|merged|pending|unsubscribed|dupes|suggestions|prune
  lookup URL           read-only: is this site/post/feed tracked? If not, the feeds found for it, validated
  add FEED_URL --tier T [--note TEXT] [--force]
                       subscribe in Feedbin and register it (`--force`: our own fetch of the feed failed)
  add-newsletter TITLE SIGNUP_URL --tier T [--note TEXT]
                       register a newsletter as pending; `sync` links it when its first email reaches Feedbin or our
                       own newsletter address (0016)
  dismiss ORIGIN_KEY   stop suggesting an origin
  follows FEEDBACK     apply the Follow clicks on the page's "Sources to consider" (0024): register each feed for our own
                       fetcher (channel `self`). Never subscribes in Feedbin. After `sync-votes`, before `extract`.
  unfollow SOURCE_ID   stop polling a feed that only our fetcher follows (the row stays, as `unsubscribed`)
  confirm              click sign-up confirmations that arrived by email (0016) for newsletters Li follows or asked
                       to follow; others are listed for Li. After `sync`.
  parse-check [--done SOURCE_ID VERDICT]
                       each new newsletter's first issue: what extract makes of it, and its HTML saved for a manual
                       comparison (RUNBOOK 3b). --done records the verdict on the sender's row.

Feedbin: GET only, except `add`, which sends POST /v2/subscriptions.json for a feed Li asked to follow. The scheduled
run never uses it: `follows` registers feeds for our own fetcher only (0024). Feeds and pages are fetched with GET; links that look like unsubscribe/share are skipped.
"""
import email.utils, hashlib, html, json, os, re, statistics, sys, time, urllib.error, urllib.parse, urllib.request
import xml.etree.ElementTree as ET
from concurrent.futures import ThreadPoolExecutor
from collections.abc import Callable, Container, Iterable, Sequence
from datetime import datetime, timedelta, timezone
from html.parser import HTMLParser
from types import ModuleType
from typing import Any, TypedDict

import pipeline as pl
from pipeline import P, Row, jload, jsave, jl_read, canon, origin_key, is_social, SRC, _in

NOW = datetime.now(timezone.utc)
TODAY = pl.TODAY
SRC_COLS = ["source_id", "kind", "title", "feed_url", "site_url", "origin_key", "publisher", "tier", "channel",
            "feedbin_subscription_id", "feedbin_feed_id", "status", "added_at", "added_via", "last_entry_at",
            "cadence_days", "entries_90d", "checked_at", "removed_at", "note"]
SUG_COLS = ["origin_key", "kind", "status", "feed_url", "site_url", "title", "signal", "story_ids", "first_suggested",
            "last_suggested", "checked_at", "note"]
TIERS_ADDABLE = ("t1_frontend", "t2_eng_ai", "t3_keyword_gated")
NEWSLETTER_URL = re.compile(r"^https?://[^/?]+/?\?[0-9a-f]{40}$")  # Feedbin's per-sender pseudo feed URL
FEED_TYPES = ("application/rss+xml", "application/atom+xml", "application/feed+json", "application/rdf+xml")
COMMON_PATHS = ("/feed", "/rss.xml", "/atom.xml", "/feed.xml", "/index.xml", "/rss")
MAX_BYTES = 4_000_000
SAME_ISSUE = timedelta(hours=12)  # newsletter emails closer than this are copies of one issue

class Source(TypedDict, total=False):
    """A row of the D1 `sources` table (SRC_COLS). A new row starts without the columns it has no value for."""
    source_id: str
    kind: str
    title: str | None
    feed_url: str | None
    site_url: str | None
    origin_key: str | None
    publisher: str | None
    tier: str | None
    channel: str
    feedbin_subscription_id: int | None
    feedbin_feed_id: int | None
    status: str
    added_at: str
    added_via: str
    last_entry_at: str | None
    cadence_days: float | Any   # None until measured; Any, so sums over measured rows needn't re-check
    entries_90d: int | None
    checked_at: str | None
    removed_at: str | None
    note: str | None
class Suggestion(TypedDict, total=False):
    """A row of the D1 `source_suggestions` table (SUG_COLS), with story_ids decoded. `liked` is only in the local copy."""
    origin_key: str
    kind: str
    status: str
    feed_url: str | None
    site_url: str | None
    title: str | None
    signal: float
    story_ids: list[str]
    first_suggested: str
    last_suggested: str
    checked_at: str | None
    note: str | None
    liked: list[str]

def now_iso() -> str: return datetime.now(timezone.utc).isoformat(timespec="seconds")
def to_dt(s: str | None) -> datetime | Any:
    """None when there is no readable time. Typed `Any`, not `None`, so comparing two stored times needs no check."""
    if not s: return None
    s = str(s).strip()
    try: d = datetime.fromisoformat(s.replace("Z", "+00:00"))
    except ValueError:
        try: d = email.utils.parsedate_to_datetime(s)
        except (TypeError, ValueError, IndexError): return None
    if d is None: return None
    return d if d.tzinfo else d.replace(tzinfo=timezone.utc)
def days_ago(s: str | None) -> float | None:
    d = to_dt(s)
    return None if d is None else (NOW - d).total_seconds() / 86400
def age_or_never(s: str | None) -> float:
    a = days_ago(s); return float("inf") if a is None else a
def new_id(seed: str, taken: Container[str]) -> str:
    for n in range(100):
        i = "s_" + hashlib.sha1((seed + (f"#{n}" if n else "")).encode()).hexdigest()[:10]
        if i not in taken: return i
    raise SystemExit("could not mint a source id")
def norm_feed(u: str | None) -> str:
    """Feed URL identity: scheme-less, no www, no trailing slash. Newsletter pseudo-URLs keep their hash."""
    if not u: return ""
    p = urllib.parse.urlsplit(u.strip())
    host = p.netloc.lower()
    host = host[4:] if host.startswith("www.") else host
    return host + (p.path.rstrip("/") or "") + ("?" + p.query if p.query else "")

def is_mail_host(key: str | None) -> bool:
    """Sender domains shared by many newsletters (exact host): they say nothing about who wrote it."""
    return bool(key and key.split("/")[0] in SRC.get("mail_hosts", []))
def _cs() -> ModuleType:
    import cloudstore; return cloudstore

# ---------- activity -> status ----------
def activity(dates: Iterable[str | None], kind: str = "rss") -> tuple[str | None, float | None, int]:
    """Published times of a feed's newest entries -> (last_entry_at, cadence_days, entries_90d). Newsletter emails within
    12 hours of each other are one issue (0025): two addresses, or a resend, deliver it more than once. A cadence that
    rounds to 0 (a batch with one timestamp) says nothing about how often the feed posts, so it is None."""
    ds = sorted((d for d in (to_dt(x) for x in dates) if d and d <= NOW + timedelta(days=1)), reverse=True)
    if not ds: return None, None, 0
    if kind == "newsletter":
        issues = [ds[0]]
        for d in ds[1:]:
            if issues[-1] - d > SAME_ISSUE: issues.append(d)
        ds = issues
    year = [d for d in ds if (NOW - d).days <= 365]
    gaps = [(a - b).total_seconds() / 86400 for a, b in zip(year, year[1:])]
    cad = (round(statistics.median(gaps), 2) or None) if len(gaps) >= 2 else None
    return ds[0].isoformat(timespec="seconds"), cad, sum(1 for d in ds if (NOW - d).days <= 90)
def status_of(last_entry_at: str | None, current: str | None) -> str:
    if current in ("pending", "unsubscribed"): return current
    age = days_ago(last_entry_at)
    if age is None: return current if current == "dead" else "unchecked"
    lim = SRC.get("status_days", {"active": 45, "slow": 180, "dormant": 730})
    return "active" if age <= lim["active"] else "slow" if age <= lim["slow"] else "dormant" if age <= lim["dormant"] else "dead"

def mark_merged(rows: Iterable[Source]) -> None:
    """One live row per newsletter (0025). The same newsletter often has several rows: one per sender address (Substack
    sections, an author's sites) or per channel (Feedbin and our own address). Among live rows with the same title the
    most active, then oldest, keeps its status; the others become `merged`. Their entries are still collected with their
    own tier. Runs after status_of, which gives merged rows their real status back, so a row whose keeper went quiet or
    was unsubscribed returns by itself."""
    rank = ("active", "slow", "unchecked"); groups: dict[str, list[Source]] = {}
    hosts = {_title_key(h.split(".")[0]) for h in SRC.get("mail_hosts", [])}
    for r in rows:
        k = _title_key(r.get("title"))
        # mail from the platform itself ("Substack") is several unrelated lists under one name
        if r["kind"] == "newsletter" and r["status"] in rank and k and k not in hosts: groups.setdefault(k, []).append(r)
    for rs in groups.values():
        rs.sort(key=lambda r: (rank.index(r["status"]), r.get("added_at") or "", r["source_id"]))
        for r in rs[1:]: r["status"] = "merged"

# ---------- fetching and parsing feeds (GET only) ----------
def http_get(url: str, timeout: float = 12) -> tuple[str, str, bytes]:
    """-> (final_url, content_type, body) or raises. Follows redirects; refuses skip-listed targets."""
    if pl.skip_url(url): raise ValueError("skip-listed URL")
    req = urllib.request.Request(url, headers=dict(pl.UA, Accept="application/rss+xml, application/atom+xml, "
                                 "application/feed+json, application/xml;q=0.9, text/html;q=0.8, */*;q=0.5"))
    with urllib.request.urlopen(req, timeout=timeout) as r:
        return r.geturl(), r.headers.get("Content-Type", ""), r.read(MAX_BYTES)
def _ln(tag: Any) -> str: return tag.rsplit("}", 1)[-1] if isinstance(tag, str) else ""
def _kid(el: ET.Element, *names: str) -> ET.Element | None: return next((c for c in el if _ln(c.tag) in names), None)
def _txt(el: ET.Element, *names: str) -> str | None:
    """Text of the first child with one of these local names that has text (skips e.g. an empty atom:link in RSS)."""
    for c in el:
        if _ln(c.tag) in names and (c.text or "").strip(): return " ".join((c.text or "").split())
    return None
def parse_feed(body: bytes) -> Row | None:
    """RSS 2.0 / RSS 1.0 / Atom / JSON Feed -> {format, title, site_url, items: [{title, url, published}]} or None."""
    head = body.lstrip()[:1]
    if head == b"{":
        try: j = json.loads(body)
        except ValueError: return None
        if "jsonfeed" not in str(j.get("version", "")): return None
        return {"format": "json", "title": j.get("title"), "site_url": j.get("home_page_url"),
                "items": [{"title": i.get("title"), "url": i.get("url"), "published": i.get("date_published") or i.get("date_modified")}
                          for i in j.get("items", [])]}
    if head != b"<": return None
    try: root = ET.fromstring(body)
    except ET.ParseError: return None
    kind = _ln(root.tag)
    if kind in ("rss", "RDF"):
        ch = _kid(root, "channel")
        if ch is None: return None
        its = [e for e in root.iter() if _ln(e.tag) == "item"]
        return {"format": "rss", "title": _txt(ch, "title"), "site_url": _txt(ch, "link"),
                "items": [{"title": _txt(i, "title"), "url": _txt(i, "link"), "published": _txt(i, "pubDate", "date", "published")} for i in its]}
    if kind == "feed":
        def alt(el: ET.Element) -> str | None:
            for l in el:
                if _ln(l.tag) == "link" and l.get("rel", "alternate") == "alternate" and l.get("href"): return l.get("href")
            return None
        ents = [e for e in root if _ln(e.tag) == "entry"]
        return {"format": "atom", "title": _txt(root, "title"), "site_url": alt(root),
                "items": [{"title": _txt(e, "title"), "url": alt(e), "published": _txt(e, "published", "updated")} for e in ents]}
    return None
def validate(feed_url: str) -> Row:
    """Fetch and parse a feed. -> {feed_url (after redirects), ok, format, title, site_url, items, last_item_at, cadence_days, entries_90d, error}"""
    try:
        final, ctype, body = http_get(feed_url)
    except Exception as e:
        return {"feed_url": feed_url, "ok": False, "error": f"{type(e).__name__}: {str(e)[:120]}"}
    f = parse_feed(body)
    if not f: return {"feed_url": final, "ok": False, "error": f"not a feed ({ctype.split(';')[0] or 'unknown type'})"}
    last, cad, n90 = activity([i.get("published") for i in f["items"]])
    return {"feed_url": final, "ok": True, "format": f["format"], "title": f["title"],
            "site_url": urllib.parse.urljoin(final, f["site_url"]) if f["site_url"] else None, "items": len(f["items"]),
            "last_item_at": last, "cadence_days": cad, "entries_90d": n90, "status": status_of(last, None),
            "latest_titles": [i.get("title") for i in f["items"][:3]]}

class FeedLinks(HTMLParser):
    def __init__(s) -> None:
        super().__init__(); s.found: list[tuple[str, str]] = []
    def handle_starttag(s, tag: str, attrs: list[tuple[str, str | None]]) -> None:
        a = dict(attrs)
        if tag == "link" and "alternate" in (a.get("rel") or "").lower().split() and \
                (a.get("type") or "").split(";")[0].strip().lower() in FEED_TYPES and (href := a.get("href")):
            s.found.append((href, a.get("title") or ""))
def _page_feeds(url: str) -> tuple[str, list[str]]:
    """-> (final_url, [feed urls]) from a page's <link rel=alternate>, or [url] when the URL is itself a feed."""
    final, ctype, body = http_get(url)
    if parse_feed(body): return final, [final]
    p = FeedLinks()
    try: p.feed(body.decode("utf-8", "replace"))
    except Exception: pass
    out = []
    for href, title in p.found:
        u = urllib.parse.urljoin(final, href)
        if re.search(r"comments?(/|\b|feed)", u + " " + title, re.I) or u in out: continue
        out.append(u)
    return final, out
def platform_feed(url: str) -> str | None:
    """Feeds that platforms build from the URL itself (no page fetch needed)."""
    k = origin_key(url) or ""
    host, _, rest = k.partition("/")
    if host in ("github.com", "gitlab.com", "codeberg.org") and rest.count("/") == 1:
        return f"https://{host}/{rest}/releases.atom" if host == "github.com" else (
            f"https://{host}/{rest}/-/tags?format=atom" if host == "gitlab.com" else f"https://{host}/{rest}/releases.rss")
    if host == "medium.com" and rest: return f"https://medium.com/feed/{rest}"
    if host == "dev.to" and rest: return f"https://dev.to/feed/{rest}"
    if k.endswith(".substack.com"): return f"https://{k}/feed"
    return None
def discover(url: str, deadline: float | None = None) -> tuple[list[str], str | None]:
    """Feed URLs for a post, site or feed URL, best first: platform feed, the page's alternate links, the site root's,
    then common paths at the root."""
    out: list[str] = []; err = None
    def add(xs: Iterable[str]) -> None:
        for x in xs:
            if x not in out: out.append(x)
    pf = platform_feed(url)
    if pf: add([pf])
    if is_social(origin_key(url) or ""): return out, None
    try:
        final, found = _page_feeds(url); add(found)
    except Exception as e:
        final, err = url, f"{type(e).__name__}: {str(e)[:100]}"
    p = urllib.parse.urlsplit(final)
    root = f"{p.scheme}://{p.netloc}/"
    segs = [x for x in p.path.split("/") if x]
    # a post's own page often only links its comments feed: walk up to the section and the site root
    ups = [root + "/".join(segs[:n]) + "/" for n in range(min(len(segs) - 1, 2), 0, -1)] + [root]
    for u in ups:
        if out or (deadline and time.time() > deadline): break
        if u.rstrip("/") == final.rstrip("/"): continue
        try: add(_page_feeds(u)[1])
        except Exception: pass
    if not out:
        for base in ([root + segs[0] + "/"] if len(segs) > 1 else []) + [root]:
            for path in COMMON_PATHS:
                if out or (deadline and time.time() > deadline): break
                v = validate(urllib.parse.urljoin(base, path.lstrip("/")))
                if v["ok"] and v["items"]: add([v["feed_url"]])
    return out, (None if out else err)

# ---------- D1 registry ----------
def load_sources(cs: Any = None) -> list[Source]:
    cs = cs or _cs()
    return cs.select_all("sources", SRC_COLS, "source_id")
def load_suggestions(cs: Any = None) -> list[Suggestion]:
    cs = cs or _cs()
    rows = cs.select_all("source_suggestions", SUG_COLS, "origin_key")
    for r in rows: r["story_ids"] = json.loads(r["story_ids"] or "[]")
    return rows
def save_sources(rows: Iterable[Source], cs: Any = None) -> int:
    cs = cs or _cs()
    return cs.insert_rows("sources", SRC_COLS, [[r.get(c) for c in SRC_COLS] for r in rows], ["source_id"])
def save_suggestions(rows: Iterable[Suggestion], cs: Any = None) -> int:
    cs = cs or _cs()
    return cs.insert_rows("source_suggestions", SUG_COLS,
                          [[json.dumps(r["story_ids"]) if c == "story_ids" else r.get(c) for c in SUG_COLS] for r in rows], ["origin_key"])
def write_local(sources: list[Source] | None = None, suggestions: list[Suggestion] | None = None) -> None:
    """Local copies for extract (tiers) and finalize (origins, suggestions)."""
    if sources is not None: jsave(P("sources.json"), {"synced_at": now_iso(), "sources": sources})
    if suggestions is not None:
        idx = {r["story_id"]: r for r in jl_read(P("stories.jsonl"))}
        for s in suggestions: s["liked"] = [idx[i]["title"] for i in s["story_ids"] if i in idx and idx[i].get("title")][:5]
        jsave(P("source_suggestions.json"), {"synced_at": now_iso(), "suggestions": suggestions})

def tier_from_config(title: str | None) -> str | None:
    for t in pl.TIER_NAMES:
        if title in pl.TIERS.get(t, []): return t
    return None
def describe_sub(s: Row) -> Source:
    """Feedbin subscription -> registry fields."""
    kind = "newsletter" if NEWSLETTER_URL.match(s.get("feed_url") or "") else "rss"
    site = s.get("site_url") or ""
    sk = origin_key(canon(site) or "") if site else None
    if sk and (_in(sk.split("/")[0], SRC.get("feed_hosts", [])) or (kind == "newsletter" and is_mail_host(sk))): sk = None
    if not sk and kind == "rss" and s.get("feed_url"):
        fk = origin_key(canon(s["feed_url"]) or "")
        sk = fk if fk and not _in(fk.split("/")[0], SRC.get("feed_hosts", [])) else None
    return {"kind": kind, "title": s.get("title"), "feed_url": s.get("feed_url"), "site_url": site or None, "origin_key": sk,
            "publisher": pl.publisher_of(s.get("title")), "channel": "feedbin",
            "feedbin_subscription_id": s["id"], "feedbin_feed_id": s["feed_id"]}

def _taken_note(source_id: str) -> str: return f"received by email as {source_id}"
def take_over_pending(r: Source, meta: Row, rows: dict[str, Source]) -> Source | None:
    """A newsletter Li asked for (`add-newsletter`, status pending) whose email just arrived from the new sender row `r`:
    `r` takes over what Li gave it, and the pending row is closed with a note naming `r`, so it is listed once. A name
    match wins over a domain match, for hosts that send several newsletters. Returns the pending row or None."""
    pending = [p for p in rows.values() if p.get("status") == "pending"]
    p = confirm_match({"name": meta.get("name")}, pending) or confirm_match(meta, pending)
    if not p: return None
    for c in ("title", "publisher", "tier", "origin_key", "site_url", "added_via"):
        if p.get(c): r[c] = p[c]
    r["note"] = " ".join(x for x in (p.get("note"), r.get("note")) if x)
    p["note"] = " ".join(x for x in (p.get("note"), _taken_note(r["source_id"])) if x)
    p["status"] = "unsubscribed"; p["removed_at"] = TODAY
    return p

def merge_self_newsletters(rows: dict[str, Source], states: Iterable[Row]) -> list[str]:
    """Newsletters the fetcher received by email (0016) -> registry rows, channel `self`. `states` are its fetch_state
    rows of kind newsletter (source_id, meta, last_entry_at). The Worker picks the source_id; this only registers
    and refreshes them, so the Worker never writes `sources`. A new sender takes over the pending row Li asked for.
    Returns the titles of new rows."""
    added = []
    for st in states:
        meta = json.loads(st.get("meta") or "{}")
        sender = meta.get("sender")
        if not sender: continue
        title = meta.get("name") or sender
        r = rows.get(st["source_id"])
        if r is None:
            r = {"source_id": st["source_id"], "kind": "newsletter", "channel": "self", "status": "unchecked",
                 "added_at": now_iso(), "added_via": "self", "title": title, "publisher": pl.publisher_of(title),
                 "note": "received by email (0016)"}
            take_over_pending(r, meta, rows)
            rows[r["source_id"]] = r; added.append(r["title"] or title)
        r["feed_url"] = "mailto:" + sender
        if not r.get("title"): r["title"] = title
        tier = tier_from_config(r["title"])
        if tier: r["tier"] = tier
        last = st.get("last_entry_at")
        if last and (not r.get("last_entry_at") or to_dt(last) > to_dt(r["last_entry_at"])): r["last_entry_at"] = last
    return added

def refresh_self_feeds(rows: dict[str, Source], states: Iterable[Row], items: Iterable[Row]) -> None:
    """Activity of the feeds only our fetcher follows (channel `self`, 0024), from its own tables: Feedbin can't tell us,
    and without this they would age to dormant and be polled every 3 days. `states`: fetch_state (source_id,
    last_entry_at); `items`: fetched_items (source_id, published). Retention is about 30 days, so a feed with too few
    items to measure keeps the cadence it was registered with."""
    dates: dict[str, list[str | None]] = {}
    for it in items: dates.setdefault(it["source_id"], []).append(it["published"])
    for st in states:
        r = rows.get(st["source_id"])
        if not r or r.get("channel") != "self" or r.get("kind") != "rss": continue
        last = activity([st.get("last_entry_at")] + dates.get(st["source_id"], []))[0]
        if last and (not r.get("last_entry_at") or to_dt(last) > to_dt(r["last_entry_at"])): r["last_entry_at"] = last
        cad = activity(dates.get(st["source_id"], []))[1]
        if cad: r["cadence_days"] = cad

# ---------- sign-up confirmations (0016) ----------
CONFIRM_TEXT = re.compile(r"\b(confirm|verify|activate|yes,? (subscribe|sign me up|i want)|complete (my|your) (subscription|sign.?up))", re.I)
# CLAUDE.md: never follow unsubscribe, preference, share or account links. (skip_domains is a story filter, not this.)
NEVER_URL = re.compile(r"unsubscribe|/unsub|opt-?out|/leave/|/edit_subscription|preferences|manage|/share|sharer|/intent|/account|/profile|/settings|/login|/signin", re.I)
NEVER_TEXT = re.compile(r"unsubscribe|stop (getting|receiving)|change your email|preference|manage|opt.?out|not you|report|spam|account|log ?in|sign ?in", re.I)
CONFIRM_SUBJECT = re.compile(r"confirm|verify|activate|double opt|opt-in|complete your (sign|subscription)|one more step", re.I)
CONFIRMED_PAGE = re.compile(r"you('|’)re (now )?(subscribed|confirmed|in|all set)|subscription (is )?confirmed|confirmed|thank(s| you) for (subscribing|confirming)|welcome", re.I)

def _domain(addr: str | None) -> str: return (addr or "").rsplit("@", 1)[-1].lower().removeprefix("www.")

def confirm_match(meta: Row, rows: Iterable[Source]) -> Source | None:
    """A sign-up confirmation (the fetcher's fetch_state meta) -> the registry newsletter Li follows or asked to follow
    (0016). Matches the sender's name to the title, or its domain to the Feedbin sender domain or the sign-up page's
    origin. Shared mail hosts (substack.com, ...) only match by name or List-Id. None means Li never asked for it."""
    name = _title_key(meta.get("name") or "")
    dom = _domain(meta.get("from") or meta.get("sender"))
    lid = (meta.get("list_id") or "").lower()
    shared = is_mail_host(dom) or not dom
    for r in rows:
        if r.get("kind") != "newsletter" or r.get("channel") == "self": continue
        if r.get("status") not in ("pending", "active", "slow", "dormant", "unchecked", "merged"): continue
        rk = _title_key(r.get("title"))
        if name and rk and min(len(name), len(rk)) >= 5 and (name in rk or rk in name): return r
        hosts = {urllib.parse.urlsplit(r.get("feed_url") or "").netloc.lower().removeprefix("www."),
                 (r.get("origin_key") or "").split("/")[0].lower().removeprefix("www.")} - {""}
        for h in hosts:
            if lid and (lid == h or lid.endswith("." + h)): return r
            if not shared and not is_mail_host(h) and (dom == h or dom.endswith("." + h)): return r
    return None

def confirm_source(source_id: str, meta: Row, rows: Iterable[Source]) -> Source | None:
    """The registry newsletter that allows clicking this sender's confirmation. `sync` runs first and may already have
    closed the pending row Li asked for in favour of this sender (take_over_pending); that request still counts."""
    note = _taken_note(source_id)
    return next((r for r in rows if note in (r.get("note") or "")), None) or confirm_match(meta, rows)

def confirm_link(body: str | None) -> str | None:
    """The one link in a sign-up confirmation that confirms it, or None. Never an unsubscribe, preference or account
    link (CLAUDE.md newsletter rule), and only https."""
    for href, text in re.findall(r"<a\b[^>]*\bhref\s*=\s*[\"']([^\"']+)[\"'][^>]*>([\s\S]*?)</a\s*>", body or "", re.I):
        href = html.unescape(href).strip(); text = " ".join(html.unescape(re.sub(r"<[^>]+>", " ", text)).split())
        if not href.lower().startswith("https://") or NEVER_URL.search(href): continue
        if NEVER_TEXT.search(text) or NEVER_TEXT.search(urllib.parse.urlsplit(href).path): continue
        if CONFIRM_TEXT.search(text) or CONFIRM_TEXT.search(urllib.parse.urlsplit(href).path): return href
    return None

def confirmed_page(body: str | None) -> bool:
    text = " ".join(html.unescape(re.sub(r"<(script|style)[\s\S]*?</\1>|<[^>]+>", " ", body or "")).split())
    return bool(CONFIRMED_PAGE.search(text)) and not re.search(r"<form\b[^>]*method=[\"']?post", body or "", re.I)

def cmd_confirm() -> None:
    """Click the confirm link of sign-up confirmations for newsletters Li follows or asked to follow (0016). Others
    are printed for the report, never clicked. Each confirmation is handled once (noted on the sender's row)."""
    cs = _cs()
    rows = {r["source_id"]: r for r in load_sources(cs)}
    try: states = cs.query("SELECT source_id, meta FROM fetch_state WHERE kind = 'newsletter' AND meta LIKE '%\"confirm\"%'")
    except SystemExit: states = []
    changed: list[Source] = []; done: list[str] = []; waiting: list[str] = []
    for st in states:
        meta = json.loads(st["meta"] or "{}"); c = meta.get("confirm") or {}
        me = rows.get(st["source_id"])
        if not c.get("item_id") or not me or c["item_id"] in (me.get("note") or ""): continue
        label = f"{meta.get('name') or meta.get('sender')}: {c.get('subject')}"
        match = confirm_source(st["source_id"], meta, rows.values())
        if not match:
            waiting.append(label + " (sender not followed; Li confirms it by hand if wanted)"); continue
        body = cs.r2_get(f"mail/{(c.get('at') or '')[:10]}/{c['item_id']}.html", bucket="mail")
        link = confirm_link(body)
        outcome = "no confirm link found"
        if link:
            try:
                req = urllib.request.Request(link, headers=pl.UA)
                with urllib.request.urlopen(req, timeout=20) as resp: page = resp.read(MAX_BYTES).decode("utf-8", "replace")
                outcome = "confirmed" if confirmed_page(page) else "opened, but the page didn't say confirmed"
            except (urllib.error.URLError, TimeoutError, ValueError) as e: outcome = f"failed: {e}"
        if outcome == "confirmed" or not link:
            me["note"] = ((me.get("note") or "") + f" sign-up {outcome} {TODAY} ({c['item_id']})").strip(); changed.append(me)
        (done if outcome == "confirmed" else waiting).append(f"{label} -> {outcome} (matches {match.get('title')})")
    if changed: save_sources(changed, cs)
    print(f"sources confirm: {len(done)} confirmed, {len(waiting)} for Li")
    for x in done: print("  confirmed:", x)
    for x in waiting: print("  for Li:", x)

# ---------- first-issue parse check (0016) ----------
def first_issues(rows: dict[str, Source], items: Iterable[Row]) -> list[tuple[Source, Row]]:
    """Newsletters received by email whose first real issue (not a sign-up confirmation) has not been parse-checked
    yet -> [(row, item)]. `items` are fetched_items rows of kind newsletter, oldest first."""
    out, seen = [], set()
    for it in items:
        r = rows.get(it["source_id"])
        if not r or it["source_id"] in seen or "parse-checked" in (r.get("note") or ""): continue
        if CONFIRM_SUBJECT.search(it.get("title") or ""): continue
        seen.add(it["source_id"]); out.append((r, it))
    return out

def cmd_parse_check(a: list[str]) -> None:
    """List each new newsletter's first issue with what extract makes of it, and save its HTML for a manual read.
    `parse-check --done SOURCE_ID VERDICT` records the check on the sender's row."""
    cs = _cs()
    rows = {r["source_id"]: r for r in load_sources(cs)}
    if a[:1] == ["--done"] and len(a) >= 3:
        r = rows[a[1]]; r["note"] = ((r.get("note") or "") + f" parse-checked {TODAY}: {' '.join(a[2:])}").strip()
        save_sources([r], cs); print(f"parse-check: recorded for {r['title']}"); return
    try: items = cs.query("SELECT * FROM fetched_items WHERE kind = 'newsletter' ORDER BY first_seen_at")
    except SystemExit: items = []
    todo = first_issues(rows, items)
    if not todo: print("parse-check: no new newsletter to check"); return
    os.makedirs(P("parsecheck"), exist_ok=True)
    for r, it in todo:
        body = cs.r2_get(f"mail/{it['first_seen_at'][:10]}/{it['item_id']}.html", bucket="mail") or ""
        path = P("parsecheck", f"{it['item_id']}.html")
        with open(path, "w") as f: f.write(body)
        got, pending = pl.entry_items(pl.self_issue_entry(it, body), r.get("title") or "")
        print(f"\n== {r['title']} ({r['source_id']}): {it.get('title')}\n   email HTML: {path}\n   web version: {it.get('url')}")
        print(f"   extract: {len(got)} items, {len(pending)} links to resolve through a tracker")
        for g in got:
            print(f"   - [{g['kind']}] {g['title'][:100]} -> {g.get('raw_target') or g.get('url') or g['raw']}")

def _title_key(t: str | None) -> str: return re.sub(r"[\W_]+", "", (t or "").lower())
def rows_by_feed(rows: Iterable[Source]) -> dict[str, Source]:
    """norm_feed -> registry row that a Feedbin subscription to that feed belongs to. A feed our fetcher already follows
    (0024) keeps its row when it is later subscribed in Feedbin too; a Feedbin row for the same feed wins."""
    return {norm_feed(r["feed_url"]): r for r in sorted(rows, key=lambda r: r.get("channel") == "feedbin")
            if r.get("feed_url") and (r.get("channel") == "feedbin" or r["kind"] == "rss")}
def cmd_sync() -> None:
    import feedbin_fetch as fb
    cs = _cs(); t0 = time.time()
    subs, _, st = fb.get("/subscriptions.json?mode=extended")
    if not subs: raise SystemExit(f"sync: no subscriptions from Feedbin (HTTP {st}); registry left as is")
    rows = {r["source_id"]: r for r in load_sources(cs)}
    before = {i: dict(r) for i, r in rows.items()}
    by_sub = {r["feedbin_subscription_id"]: r for r in rows.values() if r.get("feedbin_subscription_id")}
    by_feed = rows_by_feed(rows.values())
    pending = [r for r in rows.values() if r["status"] == "pending"]
    seen, added, linked, renamed = set(), [], [], 0
    for s in subs:
        d = describe_sub(s)
        r = by_sub.get(s["id"]) or (by_feed.get(norm_feed(s["feed_url"])) if norm_feed(s["feed_url"]) else None)
        if r is None and d["kind"] == "newsletter":  # a newsletter Li signed up for: link the pending row
            tk, ok = _title_key(d["title"]), origin_key(canon(d["site_url"] or "") or "")
            def same(p: Source) -> bool:
                pk = _title_key(p["title"])
                return (p.get("origin_key") and p["origin_key"] == ok) or (min(len(pk), len(tk)) >= 5 and (pk in tk or tk in pk))
            r = next((p for p in pending if p["source_id"] not in seen and same(p)), None)
            if r: linked.append(r["title"])
        if r is None:
            r = {"source_id": new_id(s["feed_url"] or str(s["id"]), rows), "status": "unchecked", "added_at": s.get("created_at"),
                 "added_via": "feedbin", "note": None}
            rows[r["source_id"]] = r; added.append(d["title"])
        if r.get("title") and r["title"] != d["title"]: renamed += 1
        if r["status"] == "pending": d["origin_key"] = r.get("origin_key") or d["origin_key"]; d["site_url"] = r.get("site_url") or d["site_url"]
        if r.get("origin_key") and not d["origin_key"] and not is_mail_host(r["origin_key"]) and not _in((r["origin_key"] or "").split("/")[0], SRC.get("feed_hosts", [])):
            d["origin_key"] = r["origin_key"]  # learned by `suggest`, or given by add-newsletter
        if d["kind"] == "newsletter" and r.get("site_url") and is_mail_host(urllib.parse.urlsplit(d["site_url"] or "").netloc.lower().removeprefix("www.")):
            d["site_url"] = r["site_url"]  # keep the sign-up page over a shared sender domain
        r.update(d); seen.add(r["source_id"])
        cfg_tier = tier_from_config(d["title"])
        if cfg_tier: r["tier"] = cfg_tier
        if r["status"] in ("pending", "unsubscribed"): r["status"] = "unchecked"; r["removed_at"] = None
    gone = [r for r in rows.values() if r["source_id"] not in seen and r.get("channel") == "feedbin"
            and r.get("feedbin_subscription_id") and r["status"] != "unsubscribed"]
    for r in gone: r["status"] = "unsubscribed"; r["removed_at"] = TODAY
    # newest entry per feed from this run's window (free: fetch already has it)
    newest: dict[str, Any] = {}
    for e in jl_read(P("entries.jsonl")):
        p = e.get("published") or e.get("created_at")
        if p and (e["feed_id"] not in newest or p > newest[e["feed_id"]]): newest[e["feed_id"]] = p
    by_fid: dict[Any, Source] = {r["feedbin_feed_id"]: r for r in rows.values() if r.get("feedbin_feed_id") and r["status"] != "unsubscribed"}
    for fid, p in newest.items():
        r = by_fid.get(fid); at = to_dt(p)
        if r and at and at <= NOW + timedelta(days=1) and (not r.get("last_entry_at") or at > to_dt(r["last_entry_at"])):
            r["last_entry_at"] = at.isoformat(timespec="seconds")
    # weekly activity check: the newest 10 entries of each feed, from Feedbin (GET)
    every = SRC.get("check_every_days", 7); budget = SRC.get("check_budget_s", 60)
    due = sorted((r for r in by_fid.values() if age_or_never(r.get("checked_at")) >= every), key=lambda r: r.get("checked_at") or "")
    def check(r: Source) -> tuple[Source, list[str | None] | None]:
        if time.time() - t0 > budget: return r, None
        try: data, _, code = fb.get(f"/feeds/{r['feedbin_feed_id']}/entries.json?per_page=10")
        except SystemExit: return r, None  # an HTTP error on one feed: try again next run
        return r, ([(e.get("published") or e.get("created_at")) for e in data or []] if code == 200 else [])
    checked = 0
    with ThreadPoolExecutor(8) as ex:
        for r, dates in ex.map(check, due):
            if dates is None: continue
            last, cad, n90 = activity(dates, r["kind"])
            if last and (not r.get("last_entry_at") or to_dt(last) > to_dt(r["last_entry_at"])): r["last_entry_at"] = last
            r["cadence_days"], r["entries_90d"], r["checked_at"] = cad, n90, now_iso()
            if not dates: r["status"] = "dead"
            checked += 1
    try: mail_states = cs.query("SELECT source_id, meta, last_entry_at FROM fetch_state WHERE kind = 'newsletter'")
    except SystemExit: mail_states = []  # fetcher tables missing: nothing received by email yet
    by_mail = merge_self_newsletters(rows, mail_states)
    if any(r.get("channel") == "self" and r["kind"] == "rss" for r in rows.values()):
        own = "JOIN sources s ON s.source_id = x.source_id WHERE s.channel = 'self' AND s.kind = 'rss'"
        try: refresh_self_feeds(rows, cs.query(f"SELECT x.source_id, x.last_entry_at FROM fetch_state x {own}"),
                                cs.query(f"SELECT x.source_id, x.published FROM fetched_items x {own} AND x.published IS NOT NULL"))
        except SystemExit as e: print("  self-followed feeds not refreshed:", e)
    for r in rows.values(): r["status"] = status_of(r.get("last_entry_at"), r["status"]) if r["status"] != "dead" or r.get("last_entry_at") else "dead"
    mark_merged(rows.values())
    changed = [r for i, r in rows.items() if before.get(i) != r]
    save_sources(changed, cs)
    allrows = sorted(rows.values(), key=lambda r: r["source_id"]); write_local(sources=allrows)
    left = len(due) - checked
    print(f"sources sync: {len(subs)} Feedbin subscriptions, {len(added)} new, {len(linked)} pending newsletters linked, "
          f"{renamed} renamed, {len(gone)} unsubscribed; activity checked {checked}" + (f" ({left} still due)" if left else "")
          + f"; {len(changed)} rows written")
    for t in added[:20]: print("  new:", t)
    for t in linked: print("  newsletter arrived:", t)
    for t in by_mail: print("  newsletter received by email:", t)
    print("  " + summary_line(allrows))

def summary_line(rows: Iterable[Source]) -> str:
    c: dict[str, int] = {}
    for r in rows: c[r["status"]] = c.get(r["status"], 0) + 1
    return "status: " + ", ".join(f"{k} {c[k]}" for k in ("active", "slow", "dormant", "dead", "unchecked", "merged", "pending", "unsubscribed") if c.get(k))

# ---------- suggestions from feedback ----------
def cmd_suggest() -> None:
    cs = _cs(); t0 = time.time(); budget = SRC.get("suggest_budget_s", 60)
    rows = load_sources(cs); before_src = {r["source_id"]: dict(r) for r in rows}
    by_fid = {r["feedbin_feed_id"]: r for r in rows if r.get("feedbin_feed_id")}
    # learn origins of sources whose site URL doesn't say (Substack-by-email, feed proxies) from the posts they carry
    for it in jload(P("items.json"), []):
        r = by_fid.get(it.get("feed_id"))
        if r and not r.get("origin_key") and it.get("kind") in ("post", "newsletter_post"):
            k = origin_key(it.get("url"))
            if k and not is_social(k): r["origin_key"] = k
    learned = [r for r in rows if before_src[r["source_id"]] != r]
    if learned: save_sources(learned, cs)
    origins: dict[str | None, list[Source]] = {}
    for r in rows:
        if r.get("origin_key") and r["status"] != "unsubscribed": origins.setdefault(r["origin_key"], []).append(r)
    # feedback signal per origin
    idx = {r["story_id"]: r for r in jl_read(P("stories.jsonl"))}
    sig: dict[str, Any] = {}
    for sid, label in pl.story_labels().items():
        story = idx.get(sid)
        if not story or not story.get("url"): continue
        k = origin_key(story["url"])
        if not k: continue
        a = sig.setdefault(k, {"signal": 0.0, "stories": [], "url": story["url"]}); a["signal"] += label; a["stories"].append(sid)
    sugg = {s["origin_key"]: s for s in load_suggestions(cs)}; before = {k: json.dumps(v, sort_keys=True) for k, v in sugg.items()}
    minsig = SRC.get("suggest_min_signal", 2); retry = SRC.get("suggest_retry_days", 30); new, skipped = [], 0
    for k, a in sorted(sig.items(), key=lambda x: -x[1]["signal"]):
        followed = [r for r in origins.get(k, []) if r["status"] in ("active", "slow", "unchecked", "merged", "pending")]
        if followed or a["signal"] < minsig: continue
        s = sugg.get(k)
        if s:
            s["signal"] = round(a["signal"], 2)
            fresh = [i for i in a["stories"] if i not in s["story_ids"]]
            if fresh: s["story_ids"] += fresh; s["last_suggested"] = TODAY
            if not (s["status"] == "no_feed" and age_or_never(s.get("checked_at")) >= retry): continue
        if time.time() - t0 > budget: skipped += 1; continue
        social = is_social(k)
        s = s or {"origin_key": k, "kind": "social" if social else "rss", "status": "proposed", "signal": round(a["signal"], 2),
                  "story_ids": a["stories"], "first_suggested": TODAY, "last_suggested": TODAY, "note": None}
        silent = origins.get(k, [])
        if social:
            s.update({"status": "deferred", "site_url": "https://" + k, "title": k,
                      "note": "social account: tracking needs the self-hosted service (0005)"})
        else:
            feeds, err = discover(a["url"], deadline=t0 + budget)
            v = next((x for x in (validate(f) for f in feeds[:3]) if x["ok"] and x["items"]), None)
            if v and silent and any(norm_feed(v["feed_url"]) == norm_feed(r["feed_url"]) for r in silent):
                v = None; err = "the followed feed is the one that went quiet"
            if v:
                s.update({"status": "proposed", "feed_url": v["feed_url"], "site_url": v.get("site_url") or "https://" + k, "title": v.get("title") or k,
                          "note": (f"replaces silent feed: {silent[0]['title']}" if silent else None)
                         or f"{v['status']}, last post {(v.get('last_item_at') or '?')[:10]}"})
            else:
                s.update({"status": "no_feed", "site_url": "https://" + k, "title": s.get("title") or k, "note": err or "no feed found"})
        s["checked_at"] = now_iso()
        if k not in before: new.append(s)
        sugg[k] = s
    changed = [s for k, s in sugg.items() if before.get(k) != json.dumps(s, sort_keys=True)]
    if changed: save_suggestions(changed, cs)
    write_local(sources=sorted(rows, key=lambda r: r["source_id"]), suggestions=sorted(sugg.values(), key=lambda s: s["origin_key"]))
    print(f"sources suggest: {len(learned)} source origins learned, {len(sig)} liked origins, {len(new)} new suggestions"
          + (f", {skipped} left for the next run (time budget)" if skipped else ""))
    for s in new:
        print(f"  {s['status']:9} {s['origin_key']}  {s.get('feed_url') or ''}  ({s.get('note') or ''})")

# ---------- status ----------
def cmd_status(what: str = "") -> None:
    cs = _cs(); rows = load_sources(cs)
    print(summary_line(rows))
    by_kind: dict[str, Any] = {}
    for r in rows:
        if r["status"] != "unsubscribed": by_kind.setdefault(r["kind"], {}).setdefault(r["status"], 0); by_kind[r["kind"]][r["status"]] += 1
    for k, c in sorted(by_kind.items()): print(f"  {k}: " + ", ".join(f"{s} {n}" for s, n in sorted(c.items())))
    live = [r for r in rows if r["status"] in ("active", "slow", "merged") and r.get("cadence_days")]
    if live:
        per_week = sum(min(7 / max(r["cadence_days"], 0.1), 50) for r in live if r["status"] != "slow")
        print(f"  active feeds post about {per_week:.0f} entries/week in total")
    if what == "prune":
        # Candidates to unsubscribe, for Li to review (0013). Read-only: unsubscribing is not built and needs Li's go-ahead.
        ign = set(pl.TIERS.get("ignore", []))
        # `merged` rows are left out: they carry other issues of a newsletter we want (0025)
        subs = [r for r in rows if r["status"] not in ("unsubscribed", "merged")]; groups: dict[tuple[str, str | None], list[Source]] = {}
        # same title AND same origin: generic titles ("Blog", "News") on different sites are not duplicates
        for r in subs: groups.setdefault((_title_key(r["title"]), r.get("origin_key")), []).append(r)
        why: dict[Any, str] = {}
        for r in subs:
            if r["status"] == "dead": why[r["source_id"]] = "dead: last entry " + ((r.get("last_entry_at") or "never")[:10])
            elif r["title"] in ign: why[r["source_id"]] = "tier ignore"
        for rs in groups.values():
            if len(rs) < 2: continue
            keep = max(rs, key=lambda r: r.get("last_entry_at") or "")
            for r in rs:
                if r is not keep: why.setdefault(r["source_id"], f"duplicate of {keep['kind']} {keep['feed_url']}")
        out = sorted((r for r in subs if r["source_id"] in why), key=lambda r: (why[r["source_id"]].split(":")[0], r.get("last_entry_at") or ""))
        print(f"  {len(out)} prune candidates")
        for r in out:
            print(f"  {r['source_id']}\t{r['kind']}\t{r['title']}\t{r['feed_url']}\t{why[r['source_id']]}")
    elif what == "dupes":
        g: dict[str, Any] = {}
        for r in rows:
            if r["status"] != "unsubscribed": g.setdefault(_title_key(r["title"]), []).append(r)
        for k, rs in sorted(g.items()):
            if len(rs) > 1: print(f"  {rs[0]['title']}: " + "; ".join(f"{r['kind']} {r['status']} {r['feed_url']}" for r in rs))
    elif what == "suggestions":
        for s in sorted(load_suggestions(cs), key=lambda s: (s["status"], -s["signal"])):
            print(f"  {s['status']:9} {s['signal']:>4} {s['origin_key']}  {s.get('feed_url') or ''}  {s.get('note') or ''}")
    elif what:
        for r in sorted((r for r in rows if r["status"] == what), key=lambda r: r.get("last_entry_at") or "", reverse=True):
            cad = f"every {r['cadence_days']:g}d" if r.get("cadence_days") else ""
            print(f"  {(r.get('last_entry_at') or '-')[:10]}  {cad:>12}  {r['kind']:10} {r.get('tier') or '-':16} {r['title']}")

# ---------- lookup / add (Li asks to follow something) ----------
def tracked_matches(url: str, rows: Iterable[Source], subs: Iterable[Row] | None = None) -> list[Row]:
    nf, k = norm_feed(url), origin_key(canon(url) or url)
    out = [{"source_id": r["source_id"], "title": r["title"], "kind": r["kind"], "channel": r.get("channel"), "status": r["status"], "tier": r.get("tier"),
            "feed_url": r["feed_url"], "last_entry_at": r.get("last_entry_at"), "match": "feed" if norm_feed(r["feed_url"]) == nf else "origin"}
           for r in rows if r.get("feed_url") and norm_feed(r["feed_url"]) == nf or (k and r.get("origin_key") == k)]
    for s in subs or []:
        if norm_feed(s.get("feed_url")) == nf and not any(o.get("feed_url") == s["feed_url"] for o in out):
            out.append({"title": s["title"], "feed_url": s["feed_url"], "match": "feedbin (not yet in the registry: run sync)"})
    return out
def cmd_lookup(url: str) -> None:
    import feedbin_fetch as fb
    rows = load_sources(); subs, _, _ = fb.get("/subscriptions.json?mode=extended")
    res: Row = {"input": url, "origin_key": origin_key(canon(url) or url), "tracked": tracked_matches(url, rows, subs or [])}
    t0 = time.time(); feeds, err = discover(url, deadline=t0 + 40)
    res["candidates"] = []
    for f in feeds[:4]:
        v = validate(f); v["tracked"] = tracked_matches(v["feed_url"], rows, subs or [])
        res["candidates"].append(v)
    if err: res["error"] = err
    if res["origin_key"] and is_social(res["origin_key"]): res["note"] = "social account: not trackable yet (0005)"
    print(json.dumps(res, indent=1, ensure_ascii=False))

class _NoRedirect(urllib.request.HTTPRedirectHandler):
    def redirect_request(self, *a: Any, **k: Any) -> None: return None
def feedbin_subscribe(feed_url: str) -> tuple[int, Any]:
    """The one Feedbin write (0011): POST /v2/subscriptions.json. -> (status, body). 201 created, 302 already subscribed,
    300 several feeds found (body lists them), 404 no feed."""
    import feedbin_fetch as fb
    req = urllib.request.Request(fb.API + "/subscriptions.json", data=json.dumps({"feed_url": feed_url}).encode(), method="POST",
                                 headers=dict(fb.H, **{"Content-Type": "application/json; charset=utf-8"}))
    try:
        with urllib.request.build_opener(_NoRedirect).open(req, timeout=60) as r: return r.status, json.loads(r.read() or b"null")
    except urllib.error.HTTPError as e:
        if e.code == 302 and e.headers.get("Location"):
            data, _, _ = fb.get(e.headers["Location"]); return 302, data
        if e.code in (300, 404): return e.code, json.loads(e.read() or b"null") if e.code == 300 else None
        raise SystemExit(f"Feedbin HTTP {e.code} on POST /subscriptions.json")

def _flag(a: list[str], name: str, default: str | None = None) -> str | None:
    if name in a:
        i = a.index(name); v = a[i + 1] if i + 1 < len(a) else default; del a[i:i + 2]; return v
    return default
def cmd_add(a: list[str]) -> None:
    tier = _flag(a, "--tier"); note = _flag(a, "--note"); force = "--force" in a
    a = [x for x in a if x != "--force"]
    if len(a) != 1 or tier not in TIERS_ADDABLE: raise SystemExit("usage: sources.py add FEED_URL --tier t1_frontend|t2_eng_ai|t3_keyword_gated [--note TEXT] [--force]")
    url = a[0]; cs = _cs(); rows = load_sources(cs)
    hit = [m for m in tracked_matches(url, rows) if m["match"] == "feed" and m["status"] != "unsubscribed"]
    if hit: print(json.dumps({"result": "already tracked", "tracked": hit}, indent=1, ensure_ascii=False)); return
    v = validate(url)
    if not v["ok"] and not force: raise SystemExit(f"add: {url} did not validate ({v['error']}). Use lookup to find the feed, or --force if Feedbin can read it.")
    code, body = feedbin_subscribe(v["feed_url"] if v["ok"] else url)
    if code == 300: print(json.dumps({"result": "choose a feed", "options": body}, indent=1, ensure_ascii=False)); sys.exit(2)
    if code == 404 or not body: raise SystemExit(f"add: Feedbin found no feed at {url}")
    d = describe_sub(body)
    r = next((x for x in rows if x.get("feedbin_subscription_id") == body["id"]), None) or rows_by_feed(rows).get(norm_feed(body["feed_url"])) or \
        {"source_id": new_id(body["feed_url"], {x["source_id"] for x in rows}), "added_at": body.get("created_at") or now_iso(), "removed_at": None}
    sk = origin_key(canon(url) or "")
    sugg = {s["origin_key"]: s for s in load_suggestions(cs)}
    via = "suggestion" if any(k in sugg and sugg[k]["status"] in ("proposed", "no_feed") for k in (d["origin_key"], sk)) else "li"
    r.update({**d, "tier": tier_from_config(d["title"]) or tier, "note": note or r.get("note"), "added_via": r.get("added_via") or via,
              "status": "unchecked", "checked_at": now_iso() if v["ok"] else None})
    if v["ok"]:
        r.update({"last_entry_at": v["last_item_at"], "cadence_days": v["cadence_days"], "entries_90d": v["entries_90d"]})
        r["status"] = status_of(v["last_item_at"], None) if v["last_item_at"] else "unchecked"
        if not r.get("origin_key"): r["origin_key"] = origin_key(canon(v.get("site_url") or "") or "") or sk
    save_sources([r], cs)
    acc = [sugg[k] for k in {r.get("origin_key"), sk} if k in sugg and sugg[k]["status"] != "accepted"]
    for s in acc: s["status"] = "accepted"; s["note"] = f"followed {TODAY} as {r['title']}"; s["checked_at"] = now_iso()
    if acc: save_suggestions(acc, cs)
    print(json.dumps({"result": "subscribed" if code == 201 else "was already in Feedbin, registered",
                      "source": {k: r.get(k) for k in ("source_id", "title", "kind", "tier", "status", "feed_url", "site_url", "origin_key",
                                                         "last_entry_at", "cadence_days", "added_via")},
                      "suggestions_accepted": [s["origin_key"] for s in acc]}, indent=1, ensure_ascii=False))

def cmd_add_newsletter(a: list[str]) -> None:
    tier = _flag(a, "--tier"); note = _flag(a, "--note")
    if len(a) != 2 or tier not in TIERS_ADDABLE: raise SystemExit("usage: sources.py add-newsletter TITLE SIGNUP_URL --tier T [--note TEXT]")
    title, signup = a; cs = _cs(); rows = load_sources(cs)
    sk = origin_key(canon(signup) or "")
    if is_mail_host(sk): sk = None
    same = [r for r in rows if r["status"] != "unsubscribed" and (_title_key(r["title"]) == _title_key(title) or (sk and r.get("origin_key") == sk))]
    if same:
        print(json.dumps({"result": "already tracked", "tracked": [{k: r.get(k) for k in ("title", "kind", "status", "feed_url", "origin_key")} for r in same]}, indent=1, ensure_ascii=False)); return
    r: Source = {"source_id": new_id("newsletter:" + signup, {x["source_id"] for x in rows}), "kind": "newsletter", "title": title, "feed_url": None,
         "site_url": signup, "origin_key": sk, "publisher": pl.publisher_of(title), "tier": tier, "channel": "feedbin",
         "status": "pending", "added_at": now_iso(), "added_via": "li", "note": note}
    save_sources([r], cs)
    print(json.dumps({"result": "pending", "source": r, "next": "Li signs up at the sign-up page with the Feedbin newsletter address "
                      "and confirms the email in Feedbin; `sources.py sync` links the first issue to this row."}, indent=1, ensure_ascii=False))

def cmd_dismiss(k: str) -> None:
    cs = _cs(); s = next((x for x in load_suggestions(cs) if x["origin_key"] == k), None)
    if not s: raise SystemExit(f"no suggestion for {k}")
    s["status"] = "dismissed"; s["note"] = f"dismissed {TODAY}"; s["checked_at"] = now_iso(); save_suggestions([s], cs); print(f"dismissed {k}")

# ---------- Follow clicks on the digest page (0024) ----------
def tier_for_suggestion(s: Suggestion, stories: dict[str, Row]) -> str:
    """Tier for a feed followed with one click: from the areas of the stories Li liked there. `stories`: id -> record."""
    areas = [a for a in (((stories.get(i) or {}).get("features") or {}).get("area") for i in s.get("story_ids") or []) if a]
    return "t1_frontend" if areas and areas.count("frontend") * 2 >= len(areas) else "t2_eng_ai"

def apply_follows(docs: Iterable[Row], rows: dict[str, Source], sugg: dict[str, Suggestion], stories: dict[str, Row],
                  check: Callable[[str], Row] = validate) -> tuple[list[Row], list[Source], list[Suggestion]]:
    """The page's `follows` docs -> registry rows for our own fetcher (kind rss, channel self). Mutates `rows`
    (source_id -> row) and `sugg` (origin_key -> suggestion). The feed always comes from our own suggestion, never from
    the page's doc. Docs stay on the page and come back every run, so a request older than the suggestion's last
    decision (checked_at) is never applied again: a source Li dropped later stays dropped. An undo pressed after a run
    already applied the click takes the feed back out (only a feed that our fetcher alone follows).
    -> (results for the page, changed rows, changed suggestions)"""
    results: list[Row] = []; new_rows: list[Source] = []; new_sugg: list[Suggestion] = []
    def live_at(url: str | None) -> list[Source]: return [r for r in rows.values() if r["status"] != "unsubscribed" and norm_feed(r.get("feed_url")) == norm_feed(url)]
    for doc in docs:
        d = doc.get("data", doc); k = d.get("origin_key")
        if not k: continue
        s = sugg.get(k); at = to_dt(d.get("updatedAt"))
        decided = to_dt(s.get("checked_at")) if s and s["status"] in ("accepted", "dismissed") else None
        newer = bool(at and (not decided or at > decided))
        if not d.get("follow"):
            if s and s["status"] == "accepted" and newer:
                for r in live_at(s["feed_url"]):
                    if r.get("channel") == "self" and r["kind"] == "rss":
                        r.update({"status": "unsubscribed", "removed_at": TODAY}); new_rows.append(r)
                        s.update({"status": "proposed", "note": f"follow undone {TODAY}", "checked_at": now_iso()}); new_sugg.append(s)
            continue
        res = {"origin_key": k, "requested_at": d.get("updatedAt"), "title": (s or {}).get("title") or k}
        results.append(res)
        if not s or not (url := s.get("feed_url")):
            res.update(status="failed", note="no feed known for this site"); continue
        live = live_at(s["feed_url"])
        if s["status"] == "accepted" and live:
            if newer: s["checked_at"] = now_iso(); new_sugg.append(s)  # seen: it must not re-follow the feed if Li drops it later
            res.update(status="followed", title=live[0]["title"]); continue
        if decided and not newer: res["status"] = "dropped"; continue
        v: Row = {"ok": False} if live else check(url)
        feed = v["feed_url"] if v["ok"] else url
        live = live or live_at(feed)  # the suggestion may redirect to a feed we already have
        if live: r = live[0]
        else:
            title = (v.get("title") if v["ok"] else None) or s.get("title") or k
            old = next((r for r in rows.values() if norm_feed(r.get("feed_url")) in (norm_feed(feed), norm_feed(s["feed_url"]))), None)
            r = old or {"source_id": new_id(feed, rows), "added_at": now_iso(), "added_via": "suggestion"}
            r.update({"kind": "rss", "channel": "self", "title": title, "feed_url": feed, "site_url": v.get("site_url") or s.get("site_url"),
                      "origin_key": k, "publisher": pl.publisher_of(title), "tier": tier_from_config(title) or tier_for_suggestion(s, stories),
                      "feedbin_subscription_id": None, "feedbin_feed_id": None, "removed_at": None, "status": "unchecked",
                      "note": f"followed on the digest page {TODAY} (0024)" + ("" if v["ok"] else f"; not readable from the run: {v['error']}")})
            if v["ok"]:
                r.update({"last_entry_at": v["last_item_at"], "cadence_days": v["cadence_days"], "entries_90d": v["entries_90d"],
                          "checked_at": now_iso()})
                r["status"] = status_of(v["last_item_at"], None)
            rows[r["source_id"]] = r; new_rows.append(r)
        s.update({"status": "accepted", "feed_url": r["feed_url"], "note": f"followed {TODAY} as {r['title']}", "checked_at": now_iso()})
        new_sugg.append(s); res.update(status="followed", title=r["title"])
    return results, new_rows, new_sugg

def cmd_follows(path: str) -> None:
    docs = (jload(path, None) or {}).get("follows")
    if docs is None: raise SystemExit(f"follows: no `follows` list in {path} (RUNBOOK step 2)")
    if not docs: jsave(P("follows.json"), []); print("sources follows: none requested"); return
    cs = _cs(); rows = {r["source_id"]: r for r in load_sources(cs)}; sugg = {s["origin_key"]: s for s in load_suggestions(cs)}
    results, new_rows, new_sugg = apply_follows(docs, rows, sugg, {r["story_id"]: r for r in jl_read(P("stories.jsonl"))})
    if new_rows: save_sources(new_rows, cs)
    if new_sugg: save_suggestions(new_sugg, cs)
    jsave(P("follows.json"), results)
    write_local(sources=sorted(rows.values(), key=lambda r: r["source_id"]), suggestions=sorted(sugg.values(), key=lambda s: s["origin_key"]))
    print(f"sources follows: {len(new_rows)} feeds changed in our fetcher, {len(results)} requests on the page")
    for r in new_rows:
        if r["status"] == "unsubscribed": print(f"  undone: {r['title']}"); continue
        print(f"  followed: {r['title']} ({r['tier']}, {r['status']}) {r['feed_url']}  [{r['source_id']}]" + ("" if r.get("checked_at") else f"  {r['note']}"))
    for x in results:
        if x["status"] == "failed": print(f"  failed: {x['origin_key']}: {x['note']}")

def cmd_unfollow(sid: str) -> None:
    cs = _cs(); r = next((x for x in load_sources(cs) if x["source_id"] == sid), None)
    if not r or r.get("channel") != "self" or r["kind"] != "rss": raise SystemExit(f"unfollow: {sid} is not a feed that only our fetcher follows")
    r["status"] = "unsubscribed"; r["removed_at"] = TODAY; save_sources([r], cs)
    # stamp the suggestion too, so the Follow click still on the page doesn't bring the feed back
    done = [s for s in load_suggestions(cs) if s["origin_key"] == r.get("origin_key") or norm_feed(s.get("feed_url")) == norm_feed(r["feed_url"])]
    for s in done: s.update({"status": "dismissed", "note": f"unfollowed {TODAY}", "checked_at": now_iso()})
    if done: save_suggestions(done, cs)
    print(f"unfollowed {r['title']}")

if __name__ == "__main__":
    c, a = (sys.argv[1] if len(sys.argv) > 1 else ""), sys.argv[2:]
    if c == "sync": cmd_sync()
    elif c == "suggest": cmd_suggest()
    elif c == "status": cmd_status(a[0] if a else "")
    elif c == "lookup" and a: cmd_lookup(a[0])
    elif c == "add": cmd_add(a)
    elif c == "add-newsletter": cmd_add_newsletter(a)
    elif c == "dismiss" and a: cmd_dismiss(a[0])
    elif c == "follows" and a: cmd_follows(a[0])
    elif c == "unfollow" and a: cmd_unfollow(a[0])
    elif c == "confirm": cmd_confirm()
    elif c == "parse-check": cmd_parse_check(a)
    else: print(__doc__)
