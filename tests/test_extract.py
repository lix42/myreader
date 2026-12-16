import base64

import pipeline as pl


def _b64url(s):
    return base64.urlsafe_b64encode(s.encode()).decode().rstrip("=")


def test_b64_handles_urlsafe_and_missing_padding():
    assert pl.b64(_b64url("https://example.com/a?b=c")) == "https://example.com/a?b=c"
    assert pl.b64("not base64 !!") == ""


def test_decode_tracker_tldr():
    u = "https://tracking.tldrnewsletter.com/CL0/https:%2F%2Fexample.com%2Fpost%3Fa=1/1/0100abc/xyz"
    assert pl.decode_tracker(u) == "https://example.com/post?a=1"


def test_decode_tracker_kit():
    u = "https://abc.click.kit-mail.com/xyz/" + _b64url("https://example.com/kit-post")
    assert pl.decode_tracker(u) == "https://example.com/kit-post"


def test_decode_tracker_buttondown():
    u = "https://buttondown.com/c/" + _b64url("token https://example.com/bd-post more")
    assert pl.decode_tracker(u) == "https://example.com/bd-post"


def test_decode_tracker_unknown_host():
    assert pl.decode_tracker("https://example.com/c/aGVsbG8") is None


def test_link_blocks_pairs_links_with_their_block_text():
    p = pl.LinkBlocks()
    p.feed("""
      <style>a { color: red }</style>
      <table><tr><td>
        <p><a href="https://example.com/a">React 20 ships</a> with a new compiler.</p>
        <li>Read <a href="https://example.com/b">the RFC</a> and <a href="https://example.com/c">the post</a></li>
      </td></tr></table>
    """)
    by_href = {h: (a, t) for h, a, t in p.out}
    assert by_href["https://example.com/a"] == ("React 20 ships", "React 20 ships with a new compiler.")
    assert by_href["https://example.com/b"] == ("the RFC", "Read the RFC and the post")
    assert by_href["https://example.com/c"][0] == "the post"
    assert all("color" not in t for _, _, t in p.out)  # <style> text is dropped


def test_entry_items_rss_post(registry, monkeypatch):
    monkeypatch.setitem(pl.TIERS, "t1_frontend", ["Some Blog"])
    e = {"id": 1, "feed_id": 9, "url": "https://www.example.com/post/?utm_source=rss", "title": " A post ",
         "summary": "<p>Hello &amp; <b>welcome</b></p>", "published": "2026-12-01T00:00:00Z", "created_at": "2026-12-02T00:00:00Z"}
    items, pending = pl.entry_items(e, "Some Blog")
    assert pending == []
    [it] = items
    assert it["url"] == "https://example.com/post"
    assert it["title"] == "A post"
    assert it["snippet"] == "Hello & welcome"
    assert it["tier"] == "t1_frontend" and it["kind"] == "post"
    assert it["published"] == "2026-12-01T00:00:00Z"


def test_entry_items_ignored_feed(registry, monkeypatch):
    monkeypatch.setitem(pl.TIERS, "ignore", ["Noise"])
    e = {"id": 1, "url": "https://example.com/x", "created_at": "2026-12-01T00:00:00Z"}
    assert pl.entry_items(e, "Noise") == ([], [])


def test_entry_items_newsletter_links(registry, sig_cfg):
    content = """
      <p><a href="https://example.com/long-read">A long read about the web platform in 2026</a></p>
      <p><a href="https://frontendfoc.us/link/1/web">Short</a> Container queries land everywhere today</p>
      <p><a href="https://example.com/unsubscribe">Unsubscribe</a></p>
      <p><a href="https://example.com/long-read">A long read about the web platform in 2026</a></p>
    """
    e = {"id": 2, "feed_id": 3, "url": "https://newsletters.feedbinusercontent.com/abc", "title": "Issue 1",
         "content": content, "created_at": "2026-12-01T00:00:00Z"}
    items, pending = pl.entry_items(e, "Some Newsletter")
    assert [i["raw"] for i in items] == ["https://example.com/long-read", "https://frontendfoc.us/link/1/web"]
    assert items[0]["title"] == "A long read about the web platform in 2026"
    assert items[1]["title"] == "Short Container queries land everywhere today"  # short anchor: block text
    assert all(i["kind"] == "newsletter_link" and i["newsletter"] == "Issue 1" for i in items)
    assert pending == ["https://frontendfoc.us/link/1/web"]


def test_entry_snippet_prefers_longer_content(monkeypatch):
    monkeypatch.setattr(pl, "SNIPPET_CHARS", 40)
    e = {"summary": "Short excerpt", "content": "<style>p{}</style><p>The full opening paragraph &amp; more text that runs on</p>"}
    assert pl.entry_snippet(e) == "The full opening paragraph & more text t"
    assert pl.entry_snippet({"summary": "<b>Only</b> a summary", "content": None}) == "Only a summary"
    assert pl.entry_snippet({"summary": "A longer summary here", "content": "<p>tiny</p>"}) == "A longer summary here"


def test_essay_newsletter_is_one_post_with_its_clean_url_and_text(registry):
    pad = "͏ ­" * 50
    content = (f"<div style='display:none'>When you save a change, what happens next?{pad}</div>"
               "<p><a href='https://bytebytego.substack.com/p/the-full-spectrum?action=restack-comment&amp;r=1'>Restack</a></p>"
               "<h1>The Full Spectrum Of Data Consistency Models</h1><p>Strong, causal and eventual consistency.</p>"
               "<p><a href='https://bytebytego.substack.com/p/the-full-spectrum?utm_source=email'>Read in app</a></p>")
    e = {"id": 3, "feed_id": 4, "url": "https://newsletters.feedbinusercontent.com/518/x.html",
         "title": "The Full Spectrum Of Data Consistency Models", "content": content, "created_at": "2026-12-10T00:00:00Z"}
    items, _ = pl.entry_items(e, "ByteByteGo")
    post = items[0]
    assert post["kind"] == "newsletter_post"
    assert post["url"] == pl.canon("https://bytebytego.substack.com/p/the-full-spectrum")
    assert "͏" not in post["snippet"] and "­" not in post["snippet"]
    assert "Strong, causal and eventual consistency." in post["snippet"]


def test_layout_table_links_get_their_own_titles(registry):
    # Web Tools Weekly: one table cell holds a whole section, so every link shares one block
    content = ("<table><tr><td>CSS Tools "
               "<a href='https://t.example/1'>Alloy</a> — A stylesheet for HTML your server renders. "
               "<a href='https://t.example/2'>Ambient CSS</a> — A physics-based lighting system for CSS."
               "</td></tr></table>")
    e = {"id": 4, "feed_id": 5, "url": "https://newsletters.feedbinusercontent.com/y.html", "title": "Web Tools #699",
         "content": content, "created_at": "2026-12-10T00:00:00Z"}
    items, _ = pl.entry_items(e, "Web Tools Weekly")
    assert [i["title"][:24] for i in items] == ["Alloy — A stylesheet for", "Ambient CSS — A physics-"]


def test_self_received_issue_is_extracted_like_a_feedbin_newsletter(registry):
    item = {"item_id": "i_1", "source_id": "s_x", "title": "Issue 1", "snippet": "s", "published": "2026-12-10T00:00:00Z",
            "first_seen_at": "2026-12-10T01:00:00Z"}
    body = "<p><a href='https://example.com/long-read'>A long read about the web platform in 2026</a></p>"
    items, _ = pl.entry_items(pl.self_issue_entry(item, body), "Some Newsletter")
    assert [(i["kind"], i["raw"]) for i in items] == [("newsletter_link", "https://example.com/long-read")]


def test_cooperpress_footer_links_are_never_queued_for_resolving(registry, sig_cfg):
    # The 2026-12-14 incident: "stop getting this newsletter" (/leave/) and "Change your email address"
    # (/edit_subscription/) sat on a resolve host, so extract sent them a HEAD/GET. Holds whatever signals.json says.
    content = """
      <p><a href="https://frontendfoc.us/link/1/web">Short</a> Container queries land everywhere today</p>
      <p><a href="https://frontendfoc.us/edit_subscription/AbC123xyz">Change your email address</a> or
         <a href="https://frontendfoc.us/leave/AbC123xyz">stop getting this newsletter</a></p>
    """
    e = {"id": 4, "feed_id": 3, "url": "https://newsletters.feedbinusercontent.com/def", "title": "Issue 2",
         "content": content, "created_at": "2026-12-01T00:00:00Z"}
    items, pending = pl.entry_items(e, "Frontend Focus")
    assert pending == ["https://frontendfoc.us/link/1/web"]
    assert [i["raw"] for i in items] == ["https://frontendfoc.us/link/1/web"]


def test_resolve_never_requests_a_subscription_link(monkeypatch):
    calls: list[str] = []

    def fake_open(req, timeout=None):
        calls.append(req.full_url)

    monkeypatch.setattr(pl.OPENER, "open", fake_open)
    assert pl.resolve("https://react.statuscode.com/leave/AbC123xyz") is None
    assert pl.resolve("https://javascriptweekly.com/edit_subscription/AbC123xyz") is None
    assert calls == []


def test_later_links_in_a_blurb_are_inline(registry, sig_cfg):
    # JS Weekly #815 (2026-12-16): the State of JS blurb also linked vite.dev, astro.build and tanstack.com/start,
    # and those homepages outranked the report itself (0020)
    content = """
      <p><a href="https://example.com/survey">The results of this year's survey are out</a></p>
      <li>Next.js leads, but <a href="https://example.com/astro">Astro</a> and
          <a href="https://example.com/tanstack">TanStack Start</a> score over 90% for satisfaction.</li>
    """
    e = {"id": 5, "feed_id": 3, "url": "https://newsletters.feedbinusercontent.com/ghi", "title": "Issue 3",
         "content": content, "created_at": "2026-12-01T00:00:00Z"}
    items, _ = pl.entry_items(e, "Some Newsletter")
    assert [(i["raw"], bool(i.get("inline"))) for i in items] == [
        ("https://example.com/survey", False), ("https://example.com/astro", False), ("https://example.com/tanstack", True)]


def test_mark_leads_flags_each_issues_first_link():
    items = [{"kind": "newsletter_post", "entry_id": 1, "url": "https://a.example/p"},
             {"kind": "newsletter_link", "entry_id": 1, "url": "https://b.example/x"},
             {"kind": "newsletter_link", "entry_id": 1, "url": "https://c.example/y"},
             {"kind": "post", "entry_id": 2, "url": "https://d.example/z"},
             {"kind": "newsletter_link", "entry_id": 3, "url": "https://e.example/w"}]
    assert [bool(i.get("lead")) for i in pl.mark_leads(items)] == [False, True, False, False, True]


def test_pages_under_the_lead_fold_into_its_story():
    # JS Weekly #815 linked the survey and four of its chapters: one story, not five
    lead = "https://2026.stateofjs.com/en-US"
    items = [{"kind": "newsletter_link", "entry_id": 1, "url": lead},
             {"kind": "newsletter_link", "entry_id": 1, "url": lead + "/libraries/build-tools"},
             {"kind": "newsletter_link", "entry_id": 1, "url": "https://2026.stateofjs.com/en-USX"},
             {"kind": "newsletter_link", "entry_id": 2, "url": lead + "/conclusion"}]
    out = pl.mark_leads(items)
    assert [i["url"] for i in out] == [lead, lead, "https://2026.stateofjs.com/en-USX", lead + "/conclusion"]
    assert out[1]["folded_from"] == lead + "/libraries/build-tools" and out[3].get("lead")
