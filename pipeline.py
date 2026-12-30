#!/usr/bin/env python3
"""myreader v0 pipeline (docs/decisions/0003, 0006).

Steps (each resumable, each fits one short shell call):
  fetch        delta-fetch Feedbin entries into data/entries.jsonl (rolling window)
  extract      entries -> items (newsletter links extracted; trackers decoded/resolved, cached)
  signals      HN + Lobsters: channel items and attention for candidate URLs
  releases     GitHub releases of the watchlist repos (watchlist.json), from the fetcher's D1 rows -> channel items (0013, 0022)
  candidates   cluster -> stories, pre-score -> data/runs/<date>/candidates.json
  finalize     merge Claude's llm.json, final score -> stories.jsonl, digest.json, state
  sync-votes   votes + opens/seen (from artifact db) -> data/feedback.jsonl events
  interests    feedback x story tags -> data/interests_learned.json (0007)
  db-import    SRC [ARTIFACT_URL]  full pull of the artifact db (dir or bundle) -> data/db/snapshot.json (0008)
  db-seed      [SNAPSHOT]  local snapshot -> data/db/seed/batch-NNN.json for seeding a new artifact (0008)
  d1-migrate   apply migrations/*.sql to the D1 database (0009)
  state-pull   [--force]  D1 -> data/ state files (start of a cloud run)
  state-push   data/ state files -> D1, changed rows only (after finalize)
  state-rebuild SRC  one-time: rebuild state from the digest page db pull (digests/votes/events) (0009)
  notes-pull   [NAME]  R2 note (default demo-ideas) -> data/notes/<file>
  notes-push   [NAME] [SRC]  data/notes/<file> -> R2, previous version kept under history/
Network: GET/HEAD only. Never follows links whose text/URL looks like unsubscribe/preferences/share.
The source registry (sync, suggest, following new sources) is in sources.py (0011).
"""
import base64, hashlib, html, json, math, os, re, shutil, sys, time, urllib.parse, urllib.request, urllib.error
from concurrent.futures import ThreadPoolExecutor
from collections.abc import Callable, Iterable
from datetime import datetime, timedelta, timezone
from html.parser import HTMLParser
from types import ModuleType
from typing import Any, TypedDict

ROOT = os.path.dirname(os.path.abspath(__file__))
DATA = os.path.join(ROOT, "data"); os.makedirs(DATA, exist_ok=True)
P = lambda *a: os.path.join(DATA, *a)
TIERS = json.load(open(os.path.join(ROOT, "tiers.json")))
SIG = json.load(open(os.path.join(ROOT, "signals.json")))
TH = SIG["thresholds"]
SNIPPET_CHARS = TH.get("snippet_chars", 600)
NOW = datetime.now(timezone.utc)
TODAY = os.environ.get("RUN_DATE") or datetime.now().strftime("%Y-%m-%d")
UA = {"User-Agent": "myreader/0.1 (+personal news digest)"}

Row = dict[str, Any]  # a record parsed from JSON or read from D1 whose keys nothing checks
class Story(TypedDict, total=False):
    """Items that share a URL, as build_stories makes them. pick_candidates adds first_seen and reported."""
    id: str
    url: str
    titles: list[str]
    sources: list[Row]
    publishers: set[str]
    tiers: set[str]
    snippets: list[str]
    hn: Row
    lobsters: Row
    primary: bool
    lead: bool
    earliest: str
    pre: float
    first_seen: str
    reported: list[str]

def jload(p: str, d: Any) -> Any:
    try: return json.load(open(p))
    except (FileNotFoundError, json.JSONDecodeError): return d
def jsave(p: str, o: Any) -> None:
    os.makedirs(os.path.dirname(p), exist_ok=True)
    tmp = p + ".tmp"; json.dump(o, open(tmp, "w"), ensure_ascii=False); os.replace(tmp, p)
def jl_read(p: str) -> list[Row]:
    if not os.path.exists(p): return []
    return [json.loads(l) for l in open(p) if l.strip()]
def jl_append(p: str, rows: Iterable[Row]) -> None:
    with open(p, "a") as f:
        for r in rows: f.write(json.dumps(r, ensure_ascii=False) + "\n")
def iso(s: str) -> datetime: return datetime.fromisoformat(s.replace("Z", "+00:00"))
def sid(url: str) -> str: return hashlib.sha1(url.encode()).hexdigest()[:12]

# ---------- tiers / publishers ----------
TIER_NAMES = ("t1_frontend", "t2_eng_ai", "t3_keyword_gated", "ignore")   # highest first: a feed in two lists gets the highest
def tier_of(title: str, feed_id: Any = None) -> str:
    """tiers.json by feed title wins; else the registry tier (set by `sources.py add`, 0011); else keyword-gated."""
    for t in TIER_NAMES:
        if title in TIERS.get(t, []): return t
    t = registry()["tiers"].get(feed_id)
    return t if t in TIER_NAMES else "t3_keyword_gated"
PUB = {f: p for p, fs in SIG["publishers"].items() for f in fs}
def publisher_of(feed_title: str | None) -> str | None: return PUB.get(feed_title, feed_title)
KW = re.compile(r"\b(" + "|".join(re.escape(k) for k in TIERS.get("t3_keywords", [])) + r")\b", re.I)

# ---------- URL canonicalization ----------
DROP_Q = re.compile(r"^(utm_.*|ref|ref_src|source|fbclid|gclid|mc_cid|mc_eid|_hsenc|_hsmi|r|s|isFreemail|triedRedirect|publication_id|post_id|token|j|cid|sc_.*|trk|via|redirect|inbox|showWelcomeOnShare)$", re.I)
def canon(u: str) -> str | None:
    try: p = urllib.parse.urlsplit(html.unescape(u.strip()))
    except ValueError: return None
    if p.scheme not in ("http", "https") or not p.netloc: return None
    host = p.netloc.lower().split(":")[0]
    if host.startswith("www."): host = host[4:]
    path = re.sub(r"/+$", "", p.path) or ""
    m = re.match(r"^/pub/([^/]+)(/p/.*)$", path) if host == "open.substack.com" else None
    if m: host, path = m.group(1) + ".substack.com", m.group(2)
    q = [(k, v) for k, v in urllib.parse.parse_qsl(p.query, keep_blank_values=True) if not DROP_Q.match(k)]
    return urllib.parse.urlunsplit(("https", host, path, urllib.parse.urlencode(q), ""))
def host_of(u: str) -> str: return urllib.parse.urlsplit(u).netloc

# ---------- source registry (0011): local copy written by sources.py ----------
SRC = SIG.get("sources", {})
def _in(host: str, domains: Iterable[str]) -> bool: return any(host == d or host.endswith("." + d) for d in domains)
def origin_key(u: str | None) -> str | None:
    """Who published a URL: the host, or host/<author> (host/<owner>/<repo>) on platforms. None for aggregators."""
    try: p = urllib.parse.urlsplit(u or "")
    except ValueError: return None
    host = p.netloc.lower().split(":")[0]
    host = host[4:] if host.startswith("www.") else host
    if not host or _in(host, SRC.get("aggregator_hosts", [])): return None
    n = SRC.get("platform_hosts", {}).get(host)
    if not n: return host
    segs = [x for x in p.path.split("/") if x][:n]
    return (host + "/" + "/".join(segs)).lower() if len(segs) == n else None
def is_social(key: str | None) -> bool: return bool(key and _in(key.split("/")[0], SRC.get("social_hosts", [])))
_REG: Row | None = None
def registry() -> Row:
    """data/sources.json (from `sources.py sync`) -> {tiers: {feedbin_feed_id or source_id: tier}, origins: {origin_key: [status]}}."""
    global _REG
    if _REG is None:
        rows = jload(P("sources.json"), {}).get("sources", [])
        _REG = {"tiers": {k: r["tier"] for r in rows if r.get("tier") and r.get("status") != "unsubscribed"
                          for k in (r.get("feedbin_feed_id"), r.get("source_id")) if k}, "origins": {}}
        for r in rows:
            if r.get("origin_key") and r.get("status") != "unsubscribed":
                _REG["origins"].setdefault(r["origin_key"], []).append(r["status"])
    return _REG
CHANNEL: dict[Any, str] = {"post": "rss", "newsletter_post": "newsletter", "newsletter_link": "newsletter", "hn": "hn", "lobsters": "lobsters", "github": "github"}
CHANNEL_PUBS = ("hn", "lobsters", "github")   # channels, not independent publishers: never count as corroboration
def via_of(sources: Iterable[Row]) -> list[Row]:
    """Channels that surfaced a story: [{name, kind, publisher}], one per publisher and channel kind."""
    out, seen = [], set()
    for x in sources:
        k = (x.get("publisher"), CHANNEL.get(x.get("kind"), x.get("kind")))
        if k in seen: continue
        seen.add(k); out.append({"name": x.get("feed") or x.get("publisher"), "kind": k[1], "publisher": k[0]})
    return out
def origin_info(url: str, suggestions: dict[str, Row]) -> Row | None:
    """Is the story's origin followed? followed | silent (only dormant/dead feeds) | pending | new. Adds a found feed.
    (Arriving through an RSS feed is not enough: link blogs post other sites' URLs.)"""
    k = origin_key(url)
    if not k: return None
    sts = registry()["origins"].get(k, [])
    if any(s in ("active", "slow", "unchecked", "merged") for s in sts): st = "followed"
    elif "pending" in sts: st = "pending"
    elif sts: st = "silent"
    else: st = "new"
    o = {"key": k, "status": st, "social": is_social(k)}
    sg = suggestions.get(k)
    if st != "followed" and sg and sg.get("status") == "proposed" and sg.get("feed_url"): o["feed"] = sg["feed_url"]
    return o
def is_homepage(u: str) -> bool:
    return urllib.parse.urlsplit(u).path.strip("/") == ""
def is_primary(u: str) -> bool:
    h, hp = host_of(u), u.split("://", 1)[-1]
    return any(h == d or h.endswith("." + d) for d in SIG["primary_domains"]) or \
        any(re.match(p, hp) for p in SIG["primary_path_patterns"])
# Links that act on Li's subscription (CLAUDE.md newsletter rule). In code, not signals.json, so retuning the config
# can never drop them. Cooperpress uses /leave/ ("stop getting this newsletter") and /edit_subscription/.
NEVER_FOLLOW_URL = re.compile(r"unsubscribe|/unsub|opt-?out|/leave/|/edit_subscription|preferences|list-manage\.com/profile", re.I)
NEVER_FOLLOW_TEXT = re.compile(r"unsubscribe|stop (getting|receiving)|opt.?out|preferences|change your email|"
                               r"edit (your )?subscription|manage (your )?subscription", re.I)
def skip_url(u: str) -> bool:
    lu = u.lower()
    if NEVER_FOLLOW_URL.search(lu): return True
    if any(p in lu for p in SIG["skip_url_patterns"]): return True
    h, hp = host_of(u), u.split("://", 1)[-1]
    for d in SIG["skip_domains"]:
        if ("/" in d and hp.startswith(d)) or h == d: return True
    return False
def skip_text(t: str) -> bool:
    t = t.lower().strip()
    if not t or NEVER_FOLLOW_TEXT.search(t): return True
    for ph in SIG["skip_link_text"]:
        if (" " in ph or len(ph) >= 9) and ph in t: return True
        if t == ph: return True
    return False

# ---------- tracker decoding (no network) ----------
def b64(s: str) -> str:
    s = s.replace("-", "+").replace("_", "/"); s += "=" * (-len(s) % 4)
    try: return base64.b64decode(s).decode("utf-8", "ignore")
    except Exception: return ""
def decode_tracker(u: str) -> str | None:
    h = host_of(u)
    if h == "tracking.tldrnewsletter.com":
        m = re.search(r"/CL0/(.+?)/\d+/", u)
        if m: return urllib.parse.unquote(m.group(1))
    if "convertkit-mail" in h or h.endswith(".click.kit-mail.com"):
        d = b64(u.rstrip("/").rsplit("/", 1)[-1])
        if d.startswith("http"): return d
    if h.startswith("buttondown"):
        m = re.search(r"/c/([^/?#]+)", u)
        d = b64(m.group(1)) if m else ""
        m2 = re.search(r"(https?://\S+)", d)
        if m2: return m2.group(1)
    return None
def needs_resolve(u: str) -> bool:
    h = host_of(u)
    return any(h == d or h.endswith("." + d) for d in SIG["resolve_hosts"]) and "/p/" not in u

class NoRedirect(urllib.request.HTTPRedirectHandler):
    def redirect_request(self, *a: Any, **k: Any) -> None: return None
OPENER = urllib.request.build_opener(NoRedirect)
def resolve(u: str, hops: int = 5) -> str | None:
    if skip_url(u): return None  # never request a subscription link, even if a caller forgot to filter
    cur = u
    for _ in range(hops):
        for method in ("HEAD", "GET"):
            try:
                r = OPENER.open(urllib.request.Request(cur, headers=UA, method=method), timeout=8)
                return cur  # 2xx: final
            except urllib.error.HTTPError as e:
                if e.code in (301, 302, 303, 307, 308) and e.headers.get("Location"):
                    nxt = urllib.parse.urljoin(cur, e.headers["Location"])
                    if skip_url(nxt): return None
                    cur = nxt; break
                if method == "HEAD" and e.code in (403, 405, 400): continue
                return cur if e.code < 500 else None
            except Exception:
                return None
        else:
            return cur
        if not needs_resolve(cur) and not decode_tracker(cur): return cur
    return cur

# ---------- newsletter HTML -> link blocks ----------
BLOCK = {"p", "li", "td", "div", "h1", "h2", "h3", "h4", "blockquote", "tr"}
class LinkBlocks(HTMLParser):
    def __init__(s) -> None:
        super().__init__(); s.out: list[tuple[str, str, str]] = []; s.stack: list[dict[str, list[Any]]] = []
        s.href: str | None = None; s.atext: list[str] = []; s.skip = 0
    def handle_starttag(s, tag: str, attrs: list[tuple[str, str | None]]) -> None:
        if tag in ("style", "script"): s.skip += 1
        if tag in BLOCK: s.stack.append({"text": [], "links": []})
        if tag == "a": s.href = dict(attrs).get("href"); s.atext = []
    def handle_endtag(s, tag: str) -> None:
        if tag in ("style", "script"): s.skip = max(0, s.skip - 1)
        if tag == "a" and s.href:
            if s.stack: s.stack[-1]["links"].append((s.href, " ".join("".join(s.atext).split())))
            s.href = None
        if tag in BLOCK and s.stack:
            b = s.stack.pop(); txt = " ".join(" ".join(b["text"]).split())
            for h, a in b["links"]: s.out.append((h, a, txt))
            if s.stack: s.stack[-1]["text"].append(txt)
    def handle_data(s, d: str) -> None:
        if s.skip: return
        if s.href is not None: s.atext.append(d)
        if s.stack: s.stack[-1]["text"].append(d)

# ---------- step: fetch ----------
def cmd_fetch(budget: float = 150) -> None:
    sys.path.insert(0, ROOT)
    import feedbin_fetch as fb
    st = jload(P("state.json"), {})
    ents = {e["id"]: e for e in jl_read(P("entries.jsonl"))}
    if not ents and os.path.exists(os.path.join(ROOT, "cache", "entries.jsonl")):  # bootstrap
        for e in jl_read(os.path.join(ROOT, "cache", "entries.jsonl")): ents[e["id"]] = e
    cursor = st.get("cursor") or max((e["created_at"] for e in ents.values()), default=(NOW - timedelta(days=TH["window_days"])).isoformat())
    since = (iso(cursor) - timedelta(hours=2)).strftime("%Y-%m-%dT%H:%M:%S.000000Z")
    url: str | None = f"{fb.API}/entries.json?per_page=100&since={since}"; t0 = time.time(); n = 0
    while url and time.time() - t0 < budget:
        data, link, _ = fb.get(url)
        for e in data or []: ents[e["id"]] = e; n += 1
        url = fb.next_link(link)
    cutoff = (NOW - timedelta(days=TH["window_days"] + 4)).isoformat()
    keep = [e for e in ents.values() if e["created_at"] >= cutoff]
    with open(P("entries.jsonl.tmp"), "w") as f:
        for e in sorted(keep, key=lambda e: e["created_at"]): f.write(json.dumps(e, ensure_ascii=False) + "\n")
    os.replace(P("entries.jsonl.tmp"), P("entries.jsonl"))
    st["cursor"] = max((e["created_at"] for e in keep), default=cursor)
    st["fetch_complete"] = url is None; jsave(P("state.json"), st)
    subs, _, _ = fb.get("/subscriptions.json"); jsave(P("subscriptions.json"), subs or [])
    print(f"fetch: {n} fetched, {len(keep)} in window, complete={url is None}")

# ---------- step: extract ----------
# Invisible characters newsletters pad their preheader with (combining grapheme joiner, soft hyphen, zero-width
# spaces and joiners, word joiner, BOM), so the inbox preview stops after the teaser.
INVISIBLE = re.compile("[\u034f\u00ad\u200b-\u200f\u2060-\u2064\ufeff]")
def plain(h: str | None) -> str:
    """HTML -> one line of plain text (script/style and invisible padding dropped)."""
    h = re.sub(r"(?is)<(script|style)\b.*?</\1>", " ", h or "")
    return " ".join(INVISIBLE.sub("", html.unescape(re.sub(r"<[^>]+>", " ", h))).split())
def entry_snippet(e: Row) -> str:
    """Up to SNIPPET_CHARS of an entry's text for the classifier: Feedbin's summary is a short excerpt, so the opening
    of the content is used when it says more. Enough for a 2-3 sentence summary (0015); it stays in local data only."""
    summ, body = plain(e.get("summary")), plain(e.get("content"))
    return (body if len(body) > len(summ) else summ)[:SNIPPET_CHARS]
SELF_NEWSLETTER = "self-newsletter:"  # entry URL of an issue the fetcher received by email (0016)
def is_newsletter_entry(e: Row) -> bool:
    u = e.get("url") or ""
    return "newsletters.feedbinusercontent.com" in u or u.startswith(SELF_NEWSLETTER)
def self_issue_entry(item: Row, body: str | None) -> Row:
    """A fetched_items newsletter row and its stored HTML -> an entry in Feedbin's shape, for entry_items (0016)."""
    return {"id": item["item_id"], "feed_id": item["source_id"], "url": SELF_NEWSLETTER + item["item_id"],
            "title": item.get("title") or "", "content": body or "", "summary": item.get("snippet") or "",
            "published": item.get("published"), "created_at": item["first_seen_at"]}
def block_title(atext: str, block: str) -> str:
    """Title for a link with short anchor text: the block's text from the anchor on. Layout-table newsletters (Web Tools
    Weekly) put a whole section in one block, so the block's start would give every link in it the same title."""
    i = block.find(atext) if atext else -1
    return (block[i:] if i >= 0 else block)[:140] or atext
def entry_items(e: Row, feed_title: str) -> tuple[list[Row], list[str]]:
    tier = tier_of(feed_title, e.get("feed_id"))
    if tier == "ignore": return [], []
    pub = publisher_of(feed_title); published = e.get("published") or e["created_at"]
    base = {"entry_id": e["id"], "feed_id": e.get("feed_id"), "feed": feed_title, "publisher": pub, "tier": tier, "published": published}
    if not is_newsletter_entry(e):
        u = canon(e.get("url") or "")
        if not u: return [], []
        return [dict(base, raw=e["url"], url=u, title=(e.get("title") or "").strip(), snippet=entry_snippet(e), kind="post")], []
    p = LinkBlocks(); p.feed(e.get("content") or ""); items, pending, seen = [], [], set()
    # essay-style newsletters (Substack etc.): the email itself is the article
    # The post's own URL, without the query: Substack's first /p/ link is often "?action=restack-comment" or a share link.
    selfu = next((canon(html.unescape(h).split("?")[0]) for h, _, _ in p.out if h and "/p/" in h and "app-link" not in h
                  and re.search(r"substack\.com|/p/", html.unescape(h))), None)
    if selfu:
        items.append(dict(base, raw=selfu, url=selfu, title=(e.get("title") or "").strip(), snippet=entry_snippet(e), kind="newsletter_post"))
    block_lead: dict[str, str] = {}  # block text -> its first kept link (0020)
    for href, atext, block in p.out:
        href = html.unescape(href or "")
        if not href.startswith("http") or href in seen or skip_text(atext) or skip_url(href): continue
        seen.add(href)
        title = atext if len(atext.split()) >= 4 else block_title(atext, block)
        if len(title) < 12: continue
        it = dict(base, raw=href, title=title, snippet=block[:SNIPPET_CHARS], kind="newsletter_link", newsletter=e.get("title"))
        # A later link in the same blurb is a reference ("Vite has leapfrogged webpack" -> vite.dev), not the story
        if block_lead.setdefault(block, href) != href: it["inline"] = True
        dec = decode_tracker(href)
        if dec: it["raw_target"] = dec
        elif needs_resolve(href): pending.append(href)
        items.append(it)
    return items, pending

def mark_leads(items: list[Row]) -> list[Row]:
    """Newsletters put their top story first: each issue's first kept link is its lead (0020). Links in the same issue
    to pages under the lead (a report's chapters) fold into the lead's story, so its signal isn't split. In place."""
    lead_url: dict[Any, str] = {}
    for it in items:
        if it.get("kind") != "newsletter_link": continue
        lu = lead_url.get(it["entry_id"])
        if lu is None:
            lead_url[it["entry_id"]] = it["url"]; it["lead"] = True
        elif it["url"].startswith(lu.rstrip("/") + "/"):
            it["folded_from"] = it["url"]; it["url"] = lu
    return items
def item_is_primary(it: Row) -> bool:
    """A primary source is the announcement itself: not an inline reference link in a newsletter blurb, and not a
    site's bare homepage, which newsletters link when they name a project (0020)."""
    return not it.get("inline") and not is_homepage(it["url"]) and is_primary(it["url"])
# ---------- entries from our own fetcher (0023) ----------
SELF_ENTRIES = "entries_self.json"  # written by `selffetch.py pull`
SELF_MAX_AGE_H = 12                 # an older pull is a previous run's: ignore it
def self_entries() -> list[Row] | None:
    """The fetcher's entries pulled for this run, or None when there is no fresh pull."""
    d = jload(P(SELF_ENTRIES), {})
    if not d.get("pulled_at") or (NOW - iso(d["pulled_at"])).total_seconds() > SELF_MAX_AGE_H * 3600: return None
    return d["entries"]
def _issue_key(feed: str | None, title: str | None) -> tuple[str, ...]: return tuple(re.sub(r"[\W_]+", "", (x or "").lower()) for x in (feed, title))
def select_entries(feedbin: Iterable[tuple[Row, str]], mine: Iterable[Row], read_from: dict[str, str]) -> list[tuple[Row, str]]:
    """Which copy of each entry the digest reads -> [(entry, feed title)]. Pure. `feedbin` is [(entry, feed title)],
    `mine` the fetcher's entries, `read_from` {"rss": ..., "newsletter": ...}, each "feedbin" (default) or "self".
    - RSS sources only the fetcher follows (registry channel `self`) are always read: Feedbin has no copy.
    - rss "self": every other RSS entry comes from the fetcher too, none from Feedbin.
    - newsletter "self": issues received by email replace Feedbin's copy of the same issue. Feedbin still supplies the
      rest, because most senders haven't moved to the fetcher's address yet (0016)."""
    rss, news = read_from.get("rss") == "self", read_from.get("newsletter") == "self"
    use = [e for e in mine if (news if is_newsletter_entry(e) else rss or e.get("self_only"))]
    have = {_issue_key(e["feed"], e.get("title")) for e in use if is_newsletter_entry(e)}
    keep = [(e, f) for e, f in feedbin if (_issue_key(f, e.get("title")) not in have if is_newsletter_entry(e) else not rss)]
    return keep + [(e, e["feed"]) for e in use]
def feedbin_entries() -> list[tuple[Row, str]]:
    """This run's Feedbin entries with their feed titles."""
    subs = {s["feed_id"]: s["title"] for s in jload(P("subscriptions.json"), []) or jload(os.path.join(ROOT, "cache", "subscriptions.json"), [])}
    return [(e, subs.get(e["feed_id"], "?")) for e in jl_read(P("entries.jsonl"))]

def extract_items(pairs: Iterable[tuple[Row, str]], budget: float = 140) -> tuple[list[Row], int]:
    """(entry, feed title) pairs -> (items, number of links still unresolved). Resolved links go to url_cache.json."""
    cutoff = (NOW - timedelta(days=TH["window_days"])).isoformat()
    cache = jload(P("url_cache.json"), {}); items: list[Row] = []; pending: list[str] = []; u: str | None
    for e, feed in pairs:
        if (e.get("published") or e["created_at"]) < cutoff: continue
        its, pend = entry_items(e, feed); items += its; pending += pend
    todo = [u for u in dict.fromkeys(pending) if u not in cache]
    t0 = time.time()
    with ThreadPoolExecutor(12) as ex:
        for i in range(0, len(todo), 48):
            if time.time() - t0 > budget: break
            chunk = todo[i:i + 48]
            for u, r in zip(chunk, ex.map(resolve, chunk)): cache[u] = r
            jsave(P("url_cache.json"), cache)
    left = sum(1 for u in todo if u not in cache)
    out = []
    for it in items:
        if it.get("kind") == "newsletter_post": out.append(it); continue
        tgt = it.pop("raw_target", None) or (cache.get(it["raw"]) if needs_resolve(it["raw"]) else it["raw"])
        if not tgt: continue
        u = canon(tgt)
        if not u or skip_url(u) or needs_resolve(u): continue
        it["url"] = u; out.append(it)
    return mark_leads(out), left
def cmd_extract() -> None:
    mine, read_from = self_entries(), SIG.get("read_from", {})
    if mine is None:  # Feedbin still has everything but the self-only sources, so the run goes on without the fetcher
        print("extract: no fetcher entries from this run (selffetch.py pull); reading everything from Feedbin")
        mine, read_from = [], {}
    pairs = select_entries(feedbin_entries(), mine, read_from)
    out, left = extract_items(pairs)
    jsave(P("items.json"), out)
    own = sum(1 for e, _ in pairs if "feed" in e)
    print(f"extract: {len(out)} items from {len(pairs)} entries ({own} read from our fetcher), unresolved left {left}" + (" (re-run extract)" if left else ""))

# ---------- step: signals ----------
def http_json(u: str) -> Any:
    try:
        with urllib.request.urlopen(urllib.request.Request(u, headers=UA), timeout=10) as r: return json.loads(r.read())
    except Exception: return None
def cmd_signals() -> None:
    items = jload(P("items.json"), []); sigcache = jload(P("signals_cache.json"), {})
    since = int((NOW - timedelta(days=2)).timestamp())
    hn = http_json(f"https://hn.algolia.com/api/v1/search?tags=story&numericFilters=created_at_i>{since},points>={TH['hn_min_points_channel']}&hitsPerPage=100") or {}
    ch = []
    for h in hn.get("hits", []):
        u = canon(h.get("url") or f"https://news.ycombinator.com/item?id={h['objectID']}")
        ch.append({"url": u, "title": h.get("title"), "publisher": "hn", "feed": "Hacker News", "tier": "channel", "kind": "hn",
                   "published": h.get("created_at"), "snippet": "", "hn": {"points": h.get("points", 0), "comments": h.get("num_comments", 0), "id": h["objectID"]}})
    lob = http_json("https://lobste.rs/hottest.json") or []
    for s in lob:
        if not s.get("url"): continue
        ch.append({"url": canon(s["url"]), "title": s["title"], "publisher": "lobsters", "feed": "Lobsters", "tier": "channel", "kind": "lobsters",
                   "published": s.get("created_at"), "snippet": " ".join(s.get("tags", [])), "lobsters": {"score": s.get("score", 0), "comments": s.get("comment_count", 0), "tags": s.get("tags", [])}})
    # attention for feed URLs (cached 6h); only URLs with corroboration>=1 non-t3 or primary
    urls = list(dict.fromkeys(i["url"] for i in items if i["tier"] != "t3_keyword_gated" or KW.search(i["title"] or "")))
    stale = [u for u in urls if u not in sigcache or time.time() - sigcache[u]["t"] > 6 * 3600][:400]
    def q(u: str) -> tuple[str, Row]:
        r = http_json("https://hn.algolia.com/api/v1/search?tags=story&restrictSearchableAttributes=url&hitsPerPage=5&query=" + urllib.parse.quote(u.split("://", 1)[1]))
        hits = [h for h in (r or {}).get("hits", []) if canon(h.get("url") or "") == u]
        best = max(hits, key=lambda h: h.get("points") or 0, default=None)
        return u, {"t": time.time(), "points": (best or {}).get("points") or 0, "comments": (best or {}).get("num_comments") or 0, "id": (best or {}).get("objectID")}
    with ThreadPoolExecutor(10) as ex:
        for u, v in ex.map(q, stale): sigcache[u] = v
    jsave(P("signals_cache.json"), sigcache); jsave(P("channel_items.json"), ch)
    print(f"signals: {len(ch)} channel items (hn {len(hn.get('hits', []))}, lobsters {len(lob)}), attention looked up {len(stale)}")

# ---------- step: releases (0013) ----------
PRERELEASE = re.compile(r"(?<![a-z])(alpha|beta|rc|canary|next|nightly|preview|pre|dev|insiders|experimental|snapshot)[.\-_]?\d*\b", re.I)
def release_level(tag: str | None) -> str | None:
    """major | minor | patch from the first x.y[.z] in a tag; on 0.x a minor bump counts as major. None if no version."""
    m = re.search(r"(\d+)\.(\d+)(?:\.(\d+))?", tag or "")
    if not m: return None
    ma, mi, pa = int(m[1]), int(m[2]), int(m[3] or 0)
    if pa: return "patch"
    return "major" if mi == 0 or ma == 0 else "minor"
def _text(s: str | None, n: int = 400) -> str:
    s = re.sub(r"<[^>]+>", " ", html.unescape(s or "")); s = re.sub(r"[#*`>\[\]_]+", " ", s)
    return re.sub(r"\s+", " ", s).strip()[:n]
RELEASE_SOURCE = "gh:"  # fetch_state / fetched_items source_id of a watchlist repo's releases.atom (0022)
def release_items(wl: Row, rows: Iterable[Row], since: datetime) -> tuple[list[Row], int]:
    """Watchlist releases the fetcher stored (fetched_items rows of kind release) -> channel items, and the number
    skipped. Pure. Per repo, newest first, the `tag` filter runs before the `per_repo` cap: in monorepos the package
    releases (@astrojs/*, @biomejs/*) would otherwise push the main package out."""
    by_repo: dict[str, list[Row]] = {}
    for x in rows: by_repo.setdefault(x["source_id"], []).append(x)
    rank = {"major": 0, "minor": 1, "patch": 2}; allow = {"major": 0, "minor": 1, "all": 2}
    out, skipped = [], 0
    for r in wl["repos"]:
        kept = 0
        for x in sorted(by_repo.get(RELEASE_SOURCE + r["repo"], []), key=lambda x: x.get("published") or "", reverse=True):
            if kept >= wl.get("per_repo", 5): break
            link = x.get("url")
            tag = urllib.parse.unquote(link.rsplit("/tag/", 1)[-1]) if link and "/tag/" in link else ""
            if r.get("tag") and not re.search(r["tag"], tag): continue
            kept += 1
            title = (x.get("title") or tag).strip(); when = x.get("published") or ""
            lvl = release_level(tag)
            try: fresh = iso(when) >= since
            except ValueError: fresh = False
            if not (link and tag and fresh and lvl) or PRERELEASE.search(tag): skipped += 1; continue
            if rank[lvl] > allow[r.get("level", "minor")]: skipped += 1; continue
            name = r["repo"].split("/")[1]
            out.append({"url": canon(link), "title": title if name.lower() in title.lower() else f"{name} {title}",
                        "publisher": "github", "feed": "GitHub releases", "tier": "channel", "kind": "github", "published": when,
                        "snippet": _text(x.get("snippet")),
                        "release": {"repo": r["repo"], "tag": tag, "level": lvl, "area": r.get("area")}})
    return out, skipped

def release_health(wl: Row, states: Iterable[Row], now: datetime) -> list[str]:
    """Watchlist repos the fetcher hasn't read in the last day, as "repo (why)". Pure."""
    st = {x["source_id"]: x for x in states}; day = now - timedelta(days=1); bad = []
    for r in wl["repos"]:
        x = st.get(RELEASE_SOURCE + r["repo"])
        if not x: bad.append(f"{r['repo']} (not fetched yet)"); continue
        if not x.get("last_ok_at") or iso(x["last_ok_at"]) < day:
            bad.append(f"{r['repo']} (HTTP {x.get('last_http')}: {(x.get('last_error') or '')[:60]})")
    return bad

def cmd_releases() -> None:
    """Stable releases of the watchlist repos, read from D1 where the fetcher Worker stores each repo's releases.atom
    (0022: the cloud run's network refuses github.com repos other than its own, 0013 read them directly). Read only."""
    wl = json.load(open(os.path.join(ROOT, "watchlist.json")))
    since = NOW - timedelta(days=wl.get("window_days", 4)); t0 = time.time()
    jsave(P("release_items.json"), [])   # a failed run must not leave an earlier run's releases behind
    cs = _cs()
    states = cs.query("SELECT source_id, last_ok_at, last_http, last_error FROM fetch_state WHERE kind = 'release'")
    rows = cs.query("SELECT source_id, url, title, snippet, published FROM fetched_items WHERE kind = 'release' AND published >= ?",
                    [since.strftime("%Y-%m-%dT%H:%M:%SZ")])
    out, skipped = release_items(wl, rows, since)
    failed = release_health(wl, states, NOW)
    jsave(P("release_items.json"), out)
    print(f"releases: {len(out)} new stable releases from {len(wl['repos']) - len(failed)} repos ({skipped} skipped: old, pre-release or below level)"
          f" in {time.time() - t0:.0f}s" + (f"; not read by the fetcher in the last day {len(failed)}: " + ", ".join(failed[:5]) if failed else ""))
    for it in out: print(f"  {it['release']['level']:5} {it['title']}  {it['url']}")

# ---------- step: candidates ----------
def pre_score(s: Story) -> float:
    pubs = {p for p in s["publishers"] if p not in CHANNEL_PUBS}
    pts = s["hn"]["points"] + s["lobsters"]["score"]
    lead = TH.get("newsletter_lead_bonus", 0.5) if s.get("lead") else 0
    return len(pubs) + (1.0 if s["primary"] else 0) + lead + 0.6 * math.log1p(pts) / math.log(10)
def build_stories(items: list[Row] | None = None) -> list[Story]:
    """Cluster items by URL and pre-score them. `items` defaults to this run's extract."""
    items = (jload(P("items.json"), []) if items is None else items) + jload(P("channel_items.json"), []) + jload(P("release_items.json"), [])
    sigcache = jload(P("signals_cache.json"), {}); stories: dict[str, Story] = {}
    for it in items:
        if not it.get("url"): continue
        s = stories.setdefault(it["url"], {"id": sid(it["url"]), "url": it["url"], "titles": [], "sources": [], "publishers": set(),
                                         "tiers": set(), "snippets": [], "hn": {"points": 0, "comments": 0, "id": None},
                                         "lobsters": {"score": 0, "comments": 0, "tags": []}, "primary": False, "lead": False,
                                         "earliest": it.get("published") or ""})
        if item_is_primary(it): s["primary"] = True
        if it.get("lead"): s["lead"] = True
        if it.get("title") and it["title"] not in s["titles"]: s["titles"].append(it["title"])
        if it.get("snippet") and len(s["snippets"]) < 3 and it["snippet"] not in s["snippets"]: s["snippets"].append(it["snippet"])
        s["sources"].append({k: it.get(k) for k in ("publisher", "feed", "feed_id", "tier", "kind", "published", "newsletter")})
        s["publishers"].add(it["publisher"]); s["tiers"].add(it["tier"])
        if it.get("published") and (not s["earliest"] or it["published"] < s["earliest"]): s["earliest"] = it["published"]
        if it.get("hn") and it["hn"]["points"] > s["hn"]["points"]: s["hn"] = it["hn"]
        if it.get("lobsters"): s["lobsters"] = it["lobsters"]
    for s in stories.values():
        c = sigcache.get(s["url"])
        if c and c["points"] > s["hn"]["points"]: s["hn"] = {"points": c["points"], "comments": c["comments"], "id": c["id"]}
    out = []
    for s in stories.values():
        only_t3 = s["tiers"] <= {"t3_keyword_gated"}
        if only_t3 and not any(KW.search(t) for t in s["titles"]) and s["hn"]["points"] < TH["t3_ext_points"]: continue
        s["pre"] = round(pre_score(s), 3); out.append(s)
    return out
def pick_candidates(stories: list[Story], ss: dict[str, Row], n: int = 100) -> list[Story]:
    """The stories that go to the classifier. Sorts `stories` by pre-score and adds first_seen/reported in place."""
    for s in stories:
        st = ss.get(s["id"], {}); s["first_seen"] = st.get("first_seen", TODAY); s["reported"] = st.get("reported", [])
    stories.sort(key=lambda s: -s["pre"])
    # only earlier days count as reported: a same-day re-run must see the same pool finalize resets
    def done(s: Story) -> bool: return any(d != TODAY for d in s["reported"])
    pick = [s for s in stories if not done(s)][:n]
    extra = [s for s in stories if not done(s) and s not in pick and s["tiers"] & {"channel", "t2_eng_ai"} and s["hn"]["points"] >= 150][:30]
    # watchlist releases (0013) always reach the classifier: they are primary sources in areas with few newsletters
    extra += [s for s in stories if not done(s) and s not in pick and s not in extra and any(x.get("kind") == "github" for x in s["sources"])][:20]
    return pick + extra
def cmd_candidates() -> None:
    stories = build_stories(); chosen = pick_candidates(stories, jload(P("story_state.json"), {}))
    def slim(s: Story) -> Row:
        return {"id": s["id"], "url": s["url"], "titles": s["titles"][:3], "snippets": s["snippets"][:2], "pre": s["pre"],
                "publishers": sorted(s["publishers"]), "tiers": sorted(s["tiers"]), "primary": s["primary"], "lead": s["lead"],
                "hn": s["hn"], "lobsters": s["lobsters"]["score"], "earliest": (s["earliest"] or "")[:10], "first_seen": s["first_seen"],
                "via": via_of(s["sources"])}
    run = P("runs", TODAY); os.makedirs(run, exist_ok=True)
    jsave(os.path.join(run, "candidates.json"), [slim(s) for s in chosen])
    jsave(os.path.join(run, "all_stories.json"), [dict(slim(s), sources=s["sources"]) for s in stories])
    print(f"candidates: {len(chosen)} of {len(stories)} stories -> data/runs/{TODAY}/candidates.json")

# ---------- step: finalize ----------
def final_score(f: Row, density: float) -> float:
    """Impact gates attention: corroboration/attention without substance stays low (0003, v0.1)."""
    corr = min(f["independent_publishers"] / density, 3.0)
    ext = min(math.log10(1 + f["hn_points"] + f["lobsters"]) / 3.0, 1.0)
    lead = TH.get("newsletter_lead_final", 0.5) * f.get("lead", 0)  # an issue's top story (0020)
    base = 1.5 * corr + 1.0 * f["primary"] + 1.5 * ext + lead
    return round(2.0 * f["impact"] + base * (0.2 + 0.8 * f["impact"]), 3)
def read_summary(read: dict[str, Row], ids: Iterable[str]) -> str | None:
    """The fast model's summary from reading the article (reader.py, 0017) for the first of ids that has one."""
    for i in ids:
        r = read.get(i) or {}
        if r.get("ok") and r.get("summary"): return r["summary"]
    return None
def build_tail(run: str, rows: list[Row], used: set[str], ss: dict[str, Row], last: str | None) -> tuple[list[Row], int]:
    """Everything else (0012): stories of this run that didn't make a section, so the page can replace browsing Feedbin.
    Classified ones (rows) keep area, tags and score and rank first; the rest follow by pre-score. Muted stories,
    stories merged into another and stories published in an earlier digest are left out, as is anything published
    before the previous digest date (the 10-day entries window would otherwise repeat the same tail every day).
    Returns (tail, total before the tail_max cap)."""
    by_id = {r["story_id"]: r for r in rows}
    read = jload(os.path.join(run, "read.json"), {})
    merged_away = {i for r in rows for i in r["merged"] if i != r["story_id"]}
    muted = {r["story_id"] for r in rows if r.get("muted")}
    cutoff = last or (NOW - timedelta(days=1)).strftime("%Y-%m-%d")
    out = []
    for s in jload(os.path.join(run, "all_stories.json"), []):
        i = s["id"]
        if i in used or i in merged_away or i in muted: continue
        if any(d != TODAY for d in ss.get(i, {}).get("reported", [])): continue
        pub = s.get("earliest") or ""
        if pub and pub < cutoff: continue
        r = by_id.get(i)
        hn = s.get("hn") or {}
        item = {"id": i, "title": (r["title"] if r else (s.get("titles") or [s["url"]])[0]), "url": s["url"],
                "published": pub or None, "via": [{"name": v["name"], "kind": v["kind"]} for v in (s.get("via") or [])[:4]],
                "hn": {"points": hn["points"], "url": f"https://news.ycombinator.com/item?id={hn['id']}"} if hn.get("id") else None}
        if r:
            f = r["features"]
            item.update({"area": f["area"], "impact_type": f.get("impact_type"), "score": r["score"], "tags": f.get("tags", [])[:4]})
            if r.get("summary"): item["summary"] = r["summary"]
        elif read_summary(read, [i]): item["summary"] = read_summary(read, [i])
        out.append((0 if r else 1, -(r["score"] if r else s.get("pre", 0)), item))
    out.sort(key=lambda x: x[:2])
    return [x[2] for x in out[:TH.get("tail_max", 150)]], len(out)

def cmd_finalize() -> None:
    run = P("runs", TODAY)
    cands = {c["id"]: c for c in jload(os.path.join(run, "candidates.json"), [])}
    llm = jload(os.path.join(run, "llm.json"), None)
    if llm is None: sys.exit("missing llm.json")
    read = jload(os.path.join(run, "read.json"), {})  # summaries from the articles themselves (0017)
    # merge stories Claude marked as the same entity
    groups: dict[str, Any] = {}
    for i, v in llm.items():
        if i not in cands: continue
        root = v.get("merge_into") if v.get("merge_into") in cands else i
        groups.setdefault(root, []).append(i)
    ss = jload(P("story_state.json"), {}); st0 = jload(P("state.json"), {})
    # idempotent re-run of the same day: drop this run's previous output first
    for v in ss.values(): v["reported"] = [d for d in v.get("reported", []) if d != TODAY]
    prev = [r for r in jl_read(P("stories.jsonl")) if r.get("run") != TODAY]
    with open(P("stories.jsonl"), "w") as fh:
        for r in prev: fh.write(json.dumps(r, ensure_ascii=False) + "\n")
    last = st0.get("prev_digest_date") if st0.get("last_digest_date") == TODAY else st0.get("last_digest_date")
    rows, scored, mutedl = [], [], []
    icfg, ilearned = load_interests()
    sugg = {x["origin_key"]: x for x in jload(P("source_suggestions.json"), {}).get("suggestions", [])}
    for root, ids in groups.items():
        meta = llm[root]; cs = [cands[i] for i in ids]
        pubs = {p for c in cs for p in c["publishers"] if p not in CHANNEL_PUBS}
        area = meta.get("area", "other")
        f = {"independent_publishers": len(pubs), "primary": int(any(c["primary"] for c in cs)), "impact": float(meta.get("impact", 0)),
             "hn_points": max(c["hn"]["points"] for c in cs), "lead": int(any(c.get("lead") for c in cs)), "lobsters": max(c["lobsters"] for c in cs), "area": area,
             "impact_type": meta.get("impact_type"), "pre": max(c["pre"] for c in cs),
             "tags": sorted({t.lower() for i2 in ids for t in (llm.get(i2, {}).get("tags") or [])})}
        # density follows where the coverage comes from, not the story's area
        dens = SIG["area_density"]["frontend"] if any("t1_frontend" in c["tiers"] for c in cs) else SIG["area_density"]["default"]
        sc = final_score(f, dens); first = min(c["first_seen"] for c in cs)
        iv, itag, isrc = interest_of(f["tags"], area, icfg, ilearned)
        f.update({"interest": iv, "interest_tag": itag, "interest_src": isrc, "score_base": sc})
        muted = iv <= -0.8 and f["impact"] < icfg.get("mute_impact_floor", 0.85)
        sc = round(sc * (1 + icfg.get("rank_weight", 0.4) * iv), 3)
        hn_id = next((c["hn"]["id"] for c in cs if c["hn"]["id"]), None)
        via = list({(v["publisher"], v["kind"]): v for c in cs for v in c.get("via", [])}.values())
        rec = {"run": TODAY, "story_id": root, "merged": ids, "url": cands[root]["url"], "title": meta.get("title") or cands[root]["titles"][0],
               "summary": read_summary(read, [root] + ids) or meta.get("summary", ""), "entity_key": meta.get("entity_key"), "score": sc, "features": f,
               "publishers": sorted(pubs), "first_seen": first, "hn_id": hn_id,
               "via": via, "origin": origin_info(cands[root]["url"], sugg)}
        rec["muted"] = muted; rows.append(rec)
        if muted:
            if sc >= 1.0: mutedl.append({"title": rec["title"], "tag": itag})
        else: scored.append(rec)
    jl_append(P("stories.jsonl"), rows)
    for c in cands.values(): ss.setdefault(c["id"], {"first_seen": c["first_seen"], "reported": []})
    scored.sort(key=lambda r: -r["score"]); used: set[str] = set(); sections: list[dict[str, Any]] = []
    def take(pred: Callable[[Row], bool], lim: int) -> list[Row]:
        out = [r for r in scored if r["story_id"] not in used and pred(r)][:lim]; used.update(r["story_id"] for r in out); return out
    new = take(lambda r: r["first_seen"] == TODAY and r["features"]["area"] == "frontend" and r["score"] >= TH["new"], 10)
    conf = take(lambda r: r["first_seen"] != TODAY and r["features"]["area"] == "frontend" and r["score"] >= TH["confirmed"], 8)
    other = take(lambda r: r["features"]["area"] != "frontend" and r["score"] >= TH["other_area_min"], TH["other_area_max"])
    def card(r: Row) -> Row:
        return {"id": r["story_id"], "title": r["title"], "url": r["url"], "summary": r["summary"], "area": r["features"]["area"],
                "impact_type": r["features"]["impact_type"], "score": r["score"], "sources": r["publishers"][:6],
                "tags": r["features"].get("tags", [])[:5], "interest": r["features"].get("interest", 0), "interest_tag": r["features"].get("interest_tag"),
                "hn": {"points": r["features"]["hn_points"], "url": f"https://news.ycombinator.com/item?id={r['hn_id']}"} if r["hn_id"] else None,
                "via": [{"name": v["name"], "kind": v["kind"]} for v in r["via"][:6]], "origin": r["origin"]}
    for key, title, rs in (("new", "New today: frontend", new), ("confirmed", "Confirmed this week: frontend", conf), ("other", "Outside frontend", other)):
        sections.append({"key": key, "title": title, "stories": [card(r) for r in rs]})
        for r in rs:
            for i in r["merged"]: ss.setdefault(i, {"first_seen": r["first_seen"], "reported": []})["reported"].append(TODAY)
    tail, tail_total = build_tail(run, rows, used, ss, last)
    open_sugg = sorted((x for x in sugg.values() if x.get("status") == "proposed"), key=lambda x: (-x["signal"], x["origin_key"]))
    digest = {"date": TODAY, "generated_at": NOW.isoformat(), "since": last, "sections": sections,
              "muted": mutedl[:20], "stats": {"candidates": len(cands), "stories_scored": len(scored) + len(mutedl),
                                              "tail": len(tail), "tail_total": tail_total},
              "tail": tail,
              "follows": jload(P("follows.json"), []),  # what became of the page's Follow clicks (0024)
              "source_suggestions": [{k: x.get(k) for k in ("origin_key", "kind", "title", "feed_url", "site_url", "first_suggested")}
                                     | {"liked": x.get("liked", [])[:3]} for x in open_sugg[:8]]}
    jsave(os.path.join(run, "digest.json"), digest); jsave(P("story_state.json"), ss)
    st = jload(P("state.json"), {})
    if st.get("last_digest_date") != TODAY: st["prev_digest_date"] = st.get("last_digest_date")
    st["last_digest_date"] = TODAY; jsave(P("state.json"), st)
    print(f"finalize: {sum(len(s['stories']) for s in sections)} stories in digest ({', '.join(k['key'] + '=' + str(len(k['stories'])) for k in sections)})")


# ---------- interests (0007) ----------
def load_interests() -> tuple[Row, Row]:
    cfg = jload(os.path.join(ROOT, "interests.json"), {"stated": {}, "rank_weight": 0.4, "mute_impact_floor": 0.85})
    learned = jload(P("interests_learned.json"), {})
    return cfg, learned
def interest_of(tags: list[str], area: str, cfg: Row, learned: dict[str, Row]) -> tuple[float, str | None, str | None]:
    """Most specific stated tag wins; else strongest learned tag; else area. Returns (value, tag, source)."""
    for t in tags:
        if t in cfg["stated"]: return float(cfg["stated"][t]), t, "stated"
    best = max(((learned[t]["value"], t) for t in tags if t in learned), key=lambda x: abs(x[0]), default=None)
    if best: return best[0], best[1], "learned"
    # area fallback: damped, and only with enough data (positive-only feedback inflates whole areas)
    if area in learned and learned[area]["n"] >= 5: return round(0.5 * learned[area]["value"], 3), area, "learned-area"
    return 0.0, None, None
def story_labels() -> dict[str, float]:
    """Per-story label from feedback events: latest non-zero vote (+-3) > open (+1) > seen-not-opened (-0.5)."""
    lab: dict[str, dict[str, Any]] = {}
    for e in jl_read(P("feedback.jsonl")):
        k, i = e.get("kind", "vote"), e["story_id"]
        cur = lab.setdefault(i, {"vote": 0, "open": False, "seen": False})
        if k == "vote": cur["vote"] = e.get("vote") or 0
        elif k == "open": cur["open"] = True
        elif k == "seen": cur["seen"] = True
    out = {}
    for i, c in lab.items():
        out[i] = 3.0 * c["vote"] if c["vote"] else (1.0 if c["open"] else (-0.5 if c["seen"] else None))
    return {i: v for i, v in out.items() if v is not None}
def cmd_interests() -> None:
    idx: dict[str, Row] = {}; r: Row | None
    for r in jl_read(P("stories.jsonl")): idx[r["story_id"]] = r
    agg: dict[str, Any] = {}
    for i, v in story_labels().items():
        r = idx.get(i)
        if not r: continue
        f = r.get("features", {})
        for t in set((f.get("tags") or []) + [f.get("area")]):
            if not t: continue
            a = agg.setdefault(t, {"sum": 0.0, "n": 0}); a["sum"] += v; a["n"] += 1
    learned = {t: {"value": round(max(-1.0, min(1.0, a["sum"] / 3.0 / (a["n"] + 2))), 3), "n": a["n"]} for t, a in agg.items()}
    jsave(P("interests_learned.json"), learned)
    for t, w in sorted(learned.items(), key=lambda x: -x[1]["value"]): print(f"  {w['value']:+.2f}  n={w['n']:<3} {t}")

# ---------- step: sync (votes + opens/seen) ----------
def cmd_sync_votes(path: str) -> None:
    """path: JSON {votes:[{id,data}], events:[{id:<date>, data:{opens:{sid:ts}, seen:{sid:ts}}}]} (a bare list = votes)."""
    raw = jload(path, {}); votes = raw if isinstance(raw, list) else raw.get("votes", []); evdocs = [] if isinstance(raw, list) else raw.get("events", [])
    st = jload(P("state.json"), {}); last = st.get("last_vote_sync", "")
    idx = {}
    for r in jl_read(P("stories.jsonl")): idx[r["story_id"]] = r
    def row(kind: str, ts: str, sidv: str, extra: Row) -> Row:
        r = idx.get(sidv, {})
        return dict({"kind": kind, "ts": ts, "story_id": sidv, "url": r.get("url"), "title": r.get("title"),
                     "area": r.get("features", {}).get("area"), "score": r.get("score"), "features": r.get("features")}, **extra)
    ev = []
    for v in votes:
        d = v.get("data", v); ts = d.get("updatedAt") or ""
        if ts <= last: continue
        ev.append(row("vote", ts, v.get("id") or d.get("story_id"), {"vote": d.get("vote"), "digest_date": d.get("digest_date")}))
    seen_keys = {(e.get("kind"), e["story_id"]) for e in jl_read(P("feedback.jsonl")) if e.get("kind") in ("open", "seen")}
    for doc in evdocs:
        d = doc.get("data", doc); date = doc.get("id") or d.get("date")
        for kind, key in (("open", "opens"), ("seen", "seen")):
            for sidv, ts in (d.get(key) or {}).items():
                if (kind, sidv) in seen_keys: continue
                seen_keys.add((kind, sidv)); ev.append(row(kind, ts, sidv, {"digest_date": date}))
    ev.sort(key=lambda e: e["ts"]); jl_append(P("feedback.jsonl"), ev)
    vts = [e["ts"] for e in ev if e["kind"] == "vote"]
    if vts: st["last_vote_sync"] = max(vts); jsave(P("state.json"), st)
    print(f"sync: {sum(e['kind']=='vote' for e in ev)} votes, {sum(e['kind']=='open' for e in ev)} opens, {sum(e['kind']=='seen' for e in ev)} seen")

# ---------- local copy of the artifact db (0008) ----------
DB_COLLECTIONS = ("digests", "votes", "events")
DB_SNAPSHOT = P("db", "snapshot.json")

def _db_docs_from(src: str) -> dict[str, list[Row]]:
    """src: a bundle file {collections:{name:[{id,data}]}} or a directory laid out as <dir>/<collection>/<doc_id>.json
    (what ArtifactData list/query writes with out_dir). Returns {collection: [{id, data}]}."""
    if os.path.isfile(src):
        raw = json.load(open(src)); cols = raw.get("collections", raw)
        return {c: [{"id": d["id"], "data": d.get("data", d)} for d in docs] for c, docs in cols.items()}
    out = {}
    for c in sorted(os.listdir(src)):
        cd = os.path.join(src, c)
        if not os.path.isdir(cd): continue
        out[c] = [{"id": f[:-5], "data": json.load(open(os.path.join(cd, f)))}
                  for f in sorted(os.listdir(cd)) if f.endswith(".json")]
    return out

def cmd_db_import(src: str, artifact: str = "") -> None:
    """Replace the local snapshot with a full pull of the online db. The previous snapshot is kept as snapshot.prev.json."""
    cols = _db_docs_from(src)
    unknown = sorted(set(cols) - set(DB_COLLECTIONS))
    if unknown: print("note: extra collections kept as-is:", ", ".join(unknown))
    for c in DB_COLLECTIONS: cols.setdefault(c, [])
    os.makedirs(P("db"), exist_ok=True)
    if os.path.exists(DB_SNAPSHOT): os.replace(DB_SNAPSHOT, P("db", "snapshot.prev.json"))
    snap: Row = {"taken_at": datetime.now(timezone.utc).isoformat(timespec="seconds"), "artifact": artifact,
            "collections": {c: sorted(d, key=lambda x: x["id"]) for c, d in cols.items()}}
    jsave(DB_SNAPSHOT, snap)
    print("db-import:", ", ".join(f"{c} {len(d)}" for c, d in snap["collections"].items()), "->", os.path.relpath(DB_SNAPSHOT, ROOT))

def cmd_db_seed(src: str = "") -> None:
    """Write the local snapshot out as ArtifactData batch files (<=50 set-writes each) under data/db/seed/.
    Each write points at one document file (doc_path, relative to the repo root) instead of inlining it."""
    snap = jload(src or DB_SNAPSHOT, None)
    if not snap: raise SystemExit("no local snapshot: run db-import first (see docs/setup.md)")
    seed = P("db", "seed"); writes = []
    for c, docs in snap["collections"].items():
        os.makedirs(os.path.join(seed, "docs", c), exist_ok=True)
        for d in docs:
            fp = os.path.join(seed, "docs", c, d["id"] + ".json"); jsave(fp, d["data"])
            writes.append({"op": "set", "collection": c, "doc_id": d["id"], "doc_path": os.path.relpath(fp, ROOT)})
    n = 0
    for n, i in enumerate(range(0, len(writes), 50), 1):
        jsave(os.path.join(seed, f"batch-{n:03d}.json"), writes[i:i + 50])
    print(f"db-seed: {len(writes)} docs in {n} batch file(s) from snapshot taken {snap.get('taken_at')} -> data/db/seed/")

# ---------- cloud state (0009): data/ <-> Cloudflare D1, notes <-> R2 ----------
# Each table mirrors one local file. Runs pull at the start and push after finalize; push sends only rows that
# changed since the last pull/push (data/cloud_base.json), so it is cheap to repeat and safe to re-run.
STATE_TABLES: dict[str, dict[str, Any]] = {
    "kv":                {"cols": ["key", "value"], "pk": ["key"], "order": "key"},
    "story_state":       {"cols": ["story_id", "first_seen", "reported"], "pk": ["story_id"], "order": "story_id"},
    "stories":           {"cols": ["run", "story_id", "seq", "url", "title", "area", "score", "muted", "sources", "record"],
                          "pk": ["run", "story_id"], "order": "seq"},
    "feedback":          {"cols": ["seq", "ts", "kind", "story_id", "vote", "digest_date", "record"], "pk": ["seq"], "order": "seq"},
    "interests_learned": {"cols": ["tag", "value", "n"], "pk": ["tag"], "order": "tag"},
    "url_cache":         {"cols": ["url", "target"], "pk": ["url"], "order": "url"},
}
STATE_FILES = ["state.json", "story_state.json", "stories.jsonl", "feedback.jsonl", "interests_learned.json", "url_cache.json"]
CLOUD_BASE = P("cloud_base.json")

def _cs() -> ModuleType:
    sys.path.insert(0, ROOT)
    import cloudstore; return cloudstore

def _local_rows(table: str, cs: Any) -> dict[str, list[Any]]:
    """Local file -> {pk-string: row list}, in the column order of STATE_TABLES."""
    if table == "kv":
        skip = set(cs.CFG.get("kv_local_only", []))
        rows = [[k, json.dumps(v, ensure_ascii=False)] for k, v in sorted(jload(P("state.json"), {}).items()) if k not in skip]
    elif table == "story_state":
        rows = [[i, v.get("first_seen") or "", json.dumps(v.get("reported", []))] for i, v in sorted(jload(P("story_state.json"), {}).items())]
    elif table == "stories":
        rows = [[r["run"], r["story_id"], n, r.get("url"), r.get("title"), (r.get("features") or {}).get("area"), r.get("score"),
                 int(bool(r.get("muted"))), json.dumps(r.get("publishers", [])), json.dumps(r, ensure_ascii=False)]
                for n, r in enumerate(jl_read(P("stories.jsonl")))]
    elif table == "feedback":
        rows = [[n, e.get("ts") or "", e.get("kind", "vote"), e["story_id"], e.get("vote"), e.get("digest_date"), json.dumps(e, ensure_ascii=False)]
                for n, e in enumerate(jl_read(P("feedback.jsonl")))]
    elif table == "interests_learned":
        rows = [[t, v["value"], v["n"]] for t, v in sorted(jload(P("interests_learned.json"), {}).items())]
    elif table == "url_cache":
        rows = [[u, t] for u, t in sorted(jload(P("url_cache.json"), {}).items())]
    pk = [STATE_TABLES[table]["cols"].index(k) for k in STATE_TABLES[table]["pk"]]
    return {"|".join(str(r[i]) for i in pk): r for r in rows}

def _write_local(table: str, rows: list[Row], cs: Any) -> None:
    """D1 rows (dicts) -> local file. kv keeps local-only keys (the Feedbin cursor) from the existing state.json."""
    if table == "kv":
        keep = set(cs.CFG.get("kv_local_only", []))
        st = {k: v for k, v in jload(P("state.json"), {}).items() if k in keep}
        st.update({r["key"]: json.loads(r["value"]) for r in rows}); jsave(P("state.json"), st)
    elif table == "story_state":
        jsave(P("story_state.json"), {r["story_id"]: {"first_seen": r["first_seen"], "reported": json.loads(r["reported"])} for r in rows})
    elif table in ("stories", "feedback"):
        fn = P(table + ".jsonl"); tmp = fn + ".tmp"
        with open(tmp, "w") as f:
            for r in rows: f.write(r["record"] + "\n")
        os.replace(tmp, fn)
    elif table == "interests_learned":
        jsave(P("interests_learned.json"), {r["tag"]: {"value": r["value"], "n": r["n"]} for r in rows})
    elif table == "url_cache":
        jsave(P("url_cache.json"), {r["url"]: r["target"] for r in rows})

def cmd_d1_migrate() -> None:
    cs = _cs(); applied = cs.migrate()
    print("d1-migrate:", ", ".join(applied) if applied else "up to date")

def cmd_state_pull(force: bool = False) -> None:
    """D1 -> data/ state files. Refuses to replace non-empty local state with an empty database (seed with state-push)."""
    cs = _cs()
    remote = {t: cs.select_all(t, d["cols"], d["order"]) for t, d in STATE_TABLES.items()}
    local_has = any(os.path.exists(P(f)) and os.path.getsize(P(f)) > 2 for f in STATE_FILES)
    if not any(remote.values()) and not force:
        raise SystemExit("state-pull: D1 is empty. Seed it from the Mac with `state-push` first (docs/setup.md §6), "
                         "or pass --force to start from nothing.")
    if local_has:  # one-deep backup of what this pull replaces
        bdir = P("state_backup"); os.makedirs(bdir, exist_ok=True)
        for f in STATE_FILES:
            if os.path.exists(P(f)): shutil.copy2(P(f), os.path.join(bdir, f))
    for t, rows in remote.items(): _write_local(t, rows, cs)
    jsave(CLOUD_BASE, {t: _local_rows(t, cs) for t in STATE_TABLES})
    print("state-pull:", ", ".join(f"{t} {len(r)}" for t, r in remote.items()))

def cmd_state_push() -> None:
    """data/ state files -> D1: upsert changed rows, delete rows removed locally. Without a base (first seed) it
    upserts everything and deletes nothing."""
    cs = _cs(); base = jload(CLOUD_BASE, {}); out = []
    for t, d in STATE_TABLES.items():
        local = _local_rows(t, cs); prev = base.get(t)
        changed = [r for k, r in local.items() if (prev or {}).get(k) != r]
        gone = [k for k in (prev or {}) if k not in local]
        pki = [d["cols"].index(k) for k in d["pk"]]
        if gone: cs.delete_rows(t, d["pk"], [[prev[k][i] for i in pki] for k in gone])
        cs.insert_rows(t, d["cols"], changed, d["pk"])
        base[t] = local; jsave(CLOUD_BASE, base)  # per table, so an interrupted push resumes cleanly
        out.append(f"{t} +{len(changed)}/-{len(gone)}")
    print("state-push:", ", ".join(out))

def cmd_state_rebuild(src: str) -> None:
    """One-time rebuild of run state from the digest page db (no Mac, 0009). SRC: a dir or bundle of digests/votes/events
    as for db-import. Published cards become stories.jsonl rows; their digest dates become story_state; then the votes
    and opens are synced and interests recomputed. Not recoverable: first-seen of never-published stories, url cache."""
    if any(os.path.exists(P(f)) and os.path.getsize(P(f)) > 2 for f in STATE_FILES):
        raise SystemExit("state-rebuild: local state already exists; run it in a fresh checkout")
    cols = _db_docs_from(src); digests = sorted(cols.get("digests", []), key=lambda d: d["id"])
    if not digests: raise SystemExit("state-rebuild: no digests in " + src)
    rows: list[Any] = []; ss: dict[str, Any] = {}
    for d in digests:
        g = d["data"]; date = g.get("date") or d["id"]
        for sec in g.get("sections", []):
            for c in sec.get("stories", []):
                st = ss.setdefault(c["id"], {"first_seen": date, "reported": []})
                if date not in st["reported"]: st["reported"].append(date)
                hn = c.get("hn") or {}
                hn_id = (re.search(r"id=(\d+)", hn.get("url") or "") or [None, None])[1]
                rows.append({"run": date, "story_id": c["id"], "merged": [c["id"]], "url": c.get("url"), "title": c.get("title"),
                             "summary": c.get("summary", ""), "entity_key": None, "score": c.get("score"),
                             "features": {"area": c.get("area"), "impact_type": c.get("impact_type"), "tags": c.get("tags", []),
                                          "interest": c.get("interest", 0), "interest_tag": c.get("interest_tag"),
                                          "hn_points": hn.get("points", 0), "rebuilt_from": "digest"},
                             "publishers": c.get("sources", []), "first_seen": st["first_seen"], "hn_id": hn_id, "muted": False})
    with open(P("stories.jsonl"), "w") as fh:
        for r in rows: fh.write(json.dumps(r, ensure_ascii=False) + "\n")
    jsave(P("story_state.json"), ss)
    dates = [d["data"].get("date") or d["id"] for d in digests]
    jsave(P("state.json"), {"last_digest_date": dates[-1], "prev_digest_date": dates[-2] if len(dates) > 1 else None})
    print(f"state-rebuild: {len(digests)} digests ({dates[0]} .. {dates[-1]}), {len(rows)} published stories")
    bundle = P("rebuild_feedback.json")
    jsave(bundle, {"votes": cols.get("votes", []), "events": cols.get("events", [])})
    cmd_sync_votes(bundle); cmd_interests()

def _note(name: str, cs: Any) -> tuple[str, str]:
    key = cs.CFG["notes"].get(name) or sys.exit(f"unknown note {name!r}; known: {', '.join(cs.CFG['notes'])}")
    return key, P("notes", key)

def cmd_notes_pull(name: str = "demo-ideas") -> None:
    cs = _cs(); key, path = _note(name, cs); text = cs.r2_get(key)
    if text is None: sys.exit(f"notes-pull: {key} is not in R2 yet (seed it with notes-push)")
    os.makedirs(os.path.dirname(path), exist_ok=True); open(path, "w").write(text)
    print(f"notes-pull: {key} ({len(text)} chars) -> {os.path.relpath(path, ROOT)}")

def cmd_notes_push(name: str = "demo-ideas", src: str = "") -> None:
    """Upload data/notes/<file> (or SRC). The replaced version is kept under history/<name>/<UTC time>.md first."""
    cs = _cs(); key, path = _note(name, cs); text = open(src or path).read(); cur = cs.r2_get(key)
    if cur == text: print(f"notes-push: {key} unchanged"); return
    if cur is not None: cs.r2_put(f"history/{name}/{datetime.now(timezone.utc).strftime('%Y%m%dT%H%M%SZ')}.md", cur)
    cs.r2_put(key, text); print(f"notes-push: {key} ({len(text)} chars)" + (", previous version kept in history/" if cur else ", first version"))

if __name__ == "__main__":
    c = sys.argv[1] if len(sys.argv) > 1 else ""
    a = sys.argv[2:]
    steps = {"fetch": cmd_fetch, "extract": cmd_extract, "signals": cmd_signals, "releases": cmd_releases, "candidates": cmd_candidates,
             "finalize": cmd_finalize, "interests": cmd_interests}
    if c in steps: steps[c]()
    elif c == "sync-votes": cmd_sync_votes(a[0])
    elif c == "db-import": cmd_db_import(a[0], a[1] if len(a) > 1 else "")
    elif c == "db-seed": cmd_db_seed(a[0] if a else "")
    elif c == "d1-migrate": cmd_d1_migrate()
    elif c == "state-pull": cmd_state_pull("--force" in a)
    elif c == "state-push": cmd_state_push()
    elif c == "state-rebuild": cmd_state_rebuild(a[0])
    elif c == "notes-pull": cmd_notes_pull(*a[:1])
    elif c == "notes-push": cmd_notes_push(*a[:2])
    else: print(__doc__)
