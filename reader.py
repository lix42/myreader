"""Read step (0017): fetch each candidate's article and have a fast model (Haiku) write its summary.

    python3 reader.py            # after `pipeline.py candidates`; repeat while it says "re-run read"

Needs the `anthropic` SDK (requirements.txt) and a key in MYREADER_ANTHROPIC_API_KEY (ANTHROPIC_API_KEY also works
for local runs). Cloud sessions hide ANTHROPIC_API_KEY and point ANTHROPIC_BASE_URL at Claude Code's own endpoint, so
the run uses its own variable and pins the public API URL. Without a key it skips, and the digest keeps the
classify step's summaries. The model gets no tools, so text injected into a web page can at worst spoil one summary.

Reads data/runs/D/candidates.json, writes data/runs/D/read.json as {story_id: {ok, summary?, error?, attempts}}.
Article text lives only in memory: it is never written to disk, D1, R2 or the logs. Output is counts only, because
the run's logs may be public. Resumable: ids that succeeded, or failed for good, are skipped on a re-run.
"""
import os, sys, time, threading, urllib.request, urllib.error
from collections.abc import Iterable, Mapping
from concurrent.futures import ThreadPoolExecutor, as_completed
from html.parser import HTMLParser
from http.client import HTTPMessage
from typing import IO, Any

import pipeline as pl
from pipeline import Row

CFG = pl.SIG.get("reader", {})
PROMPT = open(os.path.join(pl.ROOT, "prompts", "summarize.md")).read()
SKIP_TAGS = {"script", "style", "noscript", "svg", "nav", "header", "footer", "aside", "form", "button", "iframe",
             "template", "figure", "select"}
BLOCK_TAGS = {"p", "div", "section", "article", "main", "li", "h1", "h2", "h3", "h4", "h5", "h6", "pre", "blockquote",
              "tr", "br", "dd", "dt"}
API_URL = "https://api.anthropic.com"  # pinned: the session's ANTHROPIC_BASE_URL is Claude Code's, not ours
KEY_VARS = ("MYREADER_ANTHROPIC_API_KEY", "ANTHROPIC_API_KEY")
PERMANENT = {"no_article", "not_html", "skipped_url", "refusal"}

class ArticleText(HTMLParser):
    """Visible text of a page, with the text inside <article> and <main> kept separately (the likely post body)."""
    def __init__(s) -> None:
        super().__init__(convert_charrefs=True)
        s.skip = 0; s.depth = {"article": 0, "main": 0}
        s.parts: dict[str, list[str]] = {"article": [], "main": [], "body": []}
    def handle_starttag(s, tag: str, attrs: list[tuple[str, str | None]]) -> None:
        if tag in SKIP_TAGS: s.skip += 1
        if tag in s.depth: s.depth[tag] += 1
        if tag in BLOCK_TAGS: s._add("\n")
    def handle_startendtag(s, tag: str, attrs: list[tuple[str, str | None]]) -> None:
        if tag == "br": s._add("\n")
    def handle_endtag(s, tag: str) -> None:
        if tag in SKIP_TAGS: s.skip = max(0, s.skip - 1)
        if tag in s.depth: s.depth[tag] = max(0, s.depth[tag] - 1)
        if tag in BLOCK_TAGS: s._add("\n")
    def handle_data(s, d: str) -> None:
        if not s.skip: s._add(d)
    def _add(s, t: str) -> None:
        s.parts["body"].append(t)
        for k, n in s.depth.items():
            if n: s.parts[k].append(t)

def _clean(parts: Iterable[str]) -> str:
    lines = (" ".join(l.split()) for l in "".join(parts).split("\n"))
    return "\n".join(l for l in lines if l)

def article_text(page: str, limit: int) -> str:
    """The post's text from an HTML page: <article> if it holds enough text, else <main>, else the whole body."""
    p = ArticleText()
    try: p.feed(page); p.close()
    except Exception: pass  # malformed HTML: keep what was parsed
    for k in ("article", "main", "body"):
        t = _clean(p.parts[k])
        if len(t) >= 500 or k == "body": return t[:limit]
    return ""

class SafeRedirect(urllib.request.HTTPRedirectHandler):
    """Follow redirects, but never into a link that skip_url refuses (an unsubscribe or preference page)."""
    def redirect_request(self, req: urllib.request.Request, fp: IO[bytes], code: int, msg: str, headers: HTTPMessage,
                         newurl: str) -> urllib.request.Request | None:
        if pl.skip_url(newurl): raise urllib.error.HTTPError(newurl, 451, "redirect to a skipped URL", headers, fp)
        return super().redirect_request(req, fp, code, msg, headers, newurl)
OPENER = urllib.request.build_opener(SafeRedirect)

def fetch_page(url: str) -> tuple[str | None, str | None]:
    """GET a page. Returns (html, None) or (None, error kind). Only text/html, capped at max_bytes."""
    if pl.skip_url(url): return None, "skipped_url"
    req = urllib.request.Request(url, headers={**pl.UA, "Accept": "text/html,application/xhtml+xml"})
    try:
        with OPENER.open(req, timeout=CFG.get("fetch_timeout_s", 15)) as r:
            ctype = r.headers.get("Content-Type", "")
            if "html" not in ctype.lower(): return None, "not_html"
            body = r.read(CFG.get("max_bytes", 3_000_000))
            charset = r.headers.get_content_charset() or "utf-8"
    except urllib.error.HTTPError as e: return None, f"http_{e.code}"
    except Exception: return None, "fetch"
    try: return body.decode(charset, errors="replace"), None
    except LookupError: return body.decode("utf-8", errors="replace"), None

def summarize(client: Any, title: str, text: str) -> tuple[str | None, str | None]:
    """One model call. Returns (summary, None) or (None, error kind)."""
    try:
        resp = client.messages.create(
            model=CFG.get("model", "claude-haiku-5-5"), max_tokens=1024,
            output_config={"effort": "low"},
            system=[{"type": "text", "text": PROMPT, "cache_control": {"type": "ephemeral"}}],
            messages=[{"role": "user", "content": f"Title: {title}\n\n<article>\n{text}\n</article>"}])
    except Exception as e:
        return None, "api_" + type(e).__name__
    if resp.stop_reason == "refusal": return None, "refusal"
    out = " ".join(b.text for b in resp.content if b.type == "text").strip()
    if not out or resp.stop_reason == "max_tokens": return None, "empty"
    if out.startswith("NO_ARTICLE"): return None, "no_article"
    return " ".join(out.split()), None

def read_one(client: Any, cand: Row) -> Row:
    page, err = fetch_page(cand["url"])
    if err: return {"ok": False, "error": err}
    text = article_text(page or "", CFG.get("article_chars", 20000))
    if len(text) < 200: return {"ok": False, "error": "no_article"}
    title = (cand.get("titles") or [""])[0]
    summary, err = summarize(client, title, text)
    return {"ok": True, "summary": summary} if summary else {"ok": False, "error": err}

def todo(cands: list[Row], done: dict[str, Row]) -> list[Row]:
    """Candidates still to read: never tried, or failed for a reason worth retrying."""
    out = []
    for c in cands:
        r = done.get(c["id"])
        if r and (r.get("ok") or r.get("error") in PERMANENT or r.get("attempts", 1) >= CFG.get("max_attempts", 2)):
            continue
        out.append(c)
    return out

def api_key(env: Mapping[str, str] | None = None) -> str | None:
    """The first non-empty key variable. Never printed."""
    env = os.environ if env is None else env
    return next((env[v] for v in KEY_VARS if env.get(v)), None)

def main() -> None:
    run = pl.P("runs", pl.TODAY); path = os.path.join(run, "read.json")
    cands = pl.jload(os.path.join(run, "candidates.json"), None)
    if cands is None: sys.exit("read: no candidates.json for today; run `pipeline.py candidates` first")
    done: dict[str, Row] = pl.jload(path, {})
    left = todo(cands, done)
    if not left: return print(f"read: nothing to do ({sum(1 for r in done.values() if r.get('ok'))} summaries)")
    key = api_key()
    if not key:
        return print(f"read: no Anthropic key ({' or '.join(KEY_VARS)}); skipped, summaries fall back to classify")
    try:
        import anthropic
        client = anthropic.Anthropic(api_key=key, base_url=API_URL, timeout=45.0, max_retries=2)
    except Exception as e:  # SDK not installed (pip install -r requirements.txt)
        return print(f"read: no Anthropic client ({type(e).__name__}); skipped, summaries fall back to classify")
    t0, lock, n, timed_out = time.time(), threading.Lock(), 0, False
    ex = ThreadPoolExecutor(CFG.get("workers", 8))
    futs = {ex.submit(read_one, client, c): c["id"] for c in left}
    try:
        for f in as_completed(futs, timeout=CFG.get("budget_s", 130)):
            i = futs[f]
            try: r = f.result()
            except Exception: r = {"ok": False, "error": "crash"}
            with lock:
                r["attempts"] = done.get(i, {}).get("attempts", 0) + 1; done[i] = r; n += 1
                if n % 10 == 0: pl.jsave(path, done)
    except TimeoutError:
        timed_out = True
    ex.shutdown(wait=False, cancel_futures=True)
    with lock: pl.jsave(path, dict(done))
    errs: dict[str, int] = {}
    for i in futs.values():
        rr = done.get(i)
        if rr and not rr.get("ok"): errs[rr["error"]] = errs.get(rr["error"], 0) + 1
    remaining = len(todo(cands, done))
    print(f"read: {sum(1 for i in futs.values() if done.get(i, {}).get('ok'))} summarized, {sum(errs.values())} failed of {len(futs)} "
          f"in {time.time() - t0:.0f}s; {sum(1 for r in done.values() if r.get('ok'))} summaries in total"
          + (" (" + ", ".join(f"{k} {v}" for k, v in sorted(errs.items())) + ")" if errs else "")
          + (f"; {remaining} left, re-run read" if remaining else ""))
    if timed_out:  # don't wait for in-flight fetches past the step's budget; their ids are retried on the re-run
        sys.stdout.flush(); os._exit(0)

if __name__ == "__main__":
    main()
