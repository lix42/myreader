import pytest

import ideas

MD = """# Demo ideas

## Backlog

### `<camera>` and `<microphone>` elements (Chromium)
- Source: [Chrome 153 release notes](https://developer.chrome.com/release-notes/153), via Stefan Judis (digest 2026-11-30, story `fd99407953c5`)
- Why: shipped in Chromium with almost no coverage.
- Demo angle: declarative capture vs `getUserMedia`.
- Status: idea

### Things You Can Do With a Browser in 2027 (list)
- Source: [luruke/browser-2020](https://github.com/luruke/browser-2020), via Cooperpress (digest 2026-11-30, story `54b6de528d24`)
- Why: a curated list.
- Status: idea (source list)

### `<style>` in `<body>` with `@scope`
- Source: [`<style>` in `<body>` is now 'technically valid' HTML](https://olliewilliams.xyz/blog/style-in-body-now-valid?utm_source=x), via Cooperpress (digest 2026-12-07, story `03806ce79af1`)
- Why: valid if first child.
- Demo angle: colocate styles.
- Status: built
- Demo: https://example.com/demo

### No link here
- Why: nothing to point at.
"""


def test_parse_md_fields():
    got = ideas.parse_md(MD)
    assert [g["feature"] for g in got] == ["`<camera>` and `<microphone>` elements (Chromium)",
                                          "Things You Can Do With a Browser in 2027 (list)",
                                          "`<style>` in `<body>` with `@scope`"]
    a = got[0]
    assert a["url"] == "https://developer.chrome.com/release-notes/153"
    assert (a["source_title"], a["via"], a["digest_date"], a["story_id"]) == (
        "Chrome 153 release notes", "Stefan Judis", "2026-11-30", "fd99407953c5")
    assert a["demo_angle"] == "declarative capture vs `getUserMedia`."
    assert "status" not in a or a["status"] == "idea"
    assert got[1]["status"] == "idea" and got[1]["note"] == "source list"
    assert got[2]["source_title"] == "`<style>` in `<body>` is now 'technically valid' HTML"
    assert got[2]["status"] == "built" and got[2]["note"] == "demo: https://example.com/demo"


def test_normalize_canonicalizes_url_and_defaults():
    r = ideas.normalize({"feature": " CSS mixins ", "url": "https://www.example.com/post/?utm_source=x"}, "run", "T")
    assert r["url"] == "https://example.com/post"
    assert r["idea_id"] == ideas.idea_id("https://example.com/post?utm_medium=y")
    assert r["idea_id"].startswith("i_") and len(r["idea_id"]) == 12
    assert (r["feature"], r["status"], r["added_via"], r["added_at"], r["updated_at"], r["why"]) == (
        "CSS mixins", "idea", "run", "T", "T", None)
    assert set(r) == set(ideas.COLS)


@pytest.mark.parametrize("bad", [{"feature": "x"}, {"url": "https://a.dev/x"}, {"feature": "x", "url": "https://a.dev/x", "status": "done"},
                                 {"feature": "x", "url": "https://a.dev/x", "added_via": "bot"}])
def test_normalize_rejects(bad):
    with pytest.raises(ValueError):
        ideas.normalize(bad, "run", "T")


def test_new_only_skips_known_and_repeated_urls():
    rows = [ideas.normalize({"feature": f, "url": u}, "run", "T")
            for f, u in [("a", "https://a.dev/1"), ("b", "https://a.dev/2"), ("b again", "https://www.a.dev/2/")]]
    assert [r["feature"] for r in ideas.new_only(rows, {"https://a.dev/1"})] == ["b"]


def test_page_doc_newest_first_and_md_table_escapes():
    rows = [ideas.normalize({"feature": "old", "url": "https://a.dev/1", "digest_date": "2026-11-30"}, "backfill", "T"),
            ideas.normalize({"feature": "a|b", "url": "https://a.dev/2", "digest_date": "2026-12-09", "note": "n"}, "run", "T")]
    doc = ideas.page_doc(rows, "NOW")
    assert doc["updated_at"] == "NOW" and [i["feature"] for i in doc["ideas"]] == ["a|b", "old"]
    assert set(doc["ideas"][0]) == set(ideas.PAGE_FIELDS)
    table = ideas.md_table(rows).splitlines()
    assert table[2].startswith(f"| {rows[1]['idea_id']} | 2026-12-09 | a\\|b | idea (n) | [https://a.dev/2](https://a.dev/2) |")
