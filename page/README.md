# Digest page

`digest.html` is the source of the digest page, published as the claude.ai artifact
https://claude.ai/artifact/KASwug8xk5Z9uivqkZsfs7 (decision 0010). The pipeline never renders it; the page reads the
digest from its own database at view time, so a page change does not need a pipeline run.

## Changing the page

1. Edit `digest.html`. Write the page content only: the publish step wraps it in the doctype/head/body skeleton.
2. Publish it to the same URL with the Artifact tool: `file_path` = `page/digest.html`, `url` = the link above. In a
   session that hasn't touched the artifact yet, `read` it first (a publish to an unread artifact is refused). Leave
   `capabilities` out so the stored `db` rules carry over; omit `icon`.
3. Commit `digest.html` in the same change, so the repo and the live page match.

If the live page was changed somewhere else (it says so on read), merge that into `digest.html` before publishing.

## Data contract (shared with `pipeline.py`)

The page and the pipeline only meet in the page's database. Keep these shapes, or change both sides together:

| Collection | Doc id | Written by | Shape |
| --- | --- | --- | --- |
| `digests` | `YYYY-MM-DD` | the run (RUNBOOK step 8) | `digest.json` from `finalize`: `{date, generated_at, since, sections: [{key, title, stories: [card]}], muted, stats}` |
| `votes` | story id | the page | `{story_id, digest_date, title, url, vote: 1/-1/0, updatedAt}` |
| `annotations` | story id | the page | `{story_id, digest_date, title, url, quote, quote_source: typed/suggested/null, note, hidden, updatedAt}`: one quote (up to 400 characters) and one note per story (0026). `quote` and `note` are `""` when empty; `hidden` keeps the story off the site. Emptied, never deleted |
| `events` | `YYYY-MM-DD` | the page | `{date, opens: {story_id: ts}, seen: {story_id: ts}}` |
| `follows` | origin key, encoded | the page | `{origin_key, title, feed_url, follow: true/false, updatedAt}`: a Follow click under "Sources to consider" (0024) |
| `demo_ideas` | `all` | the run (RUNBOOK step 8, 0018) | `ideas.py` export: `{updated_at, ideas: [{idea_id, feature, url, source_title, via, digest_date, story_id, why, demo_angle, status, note, added_at}]}`, newest first; `status` is `idea`, `planned`, `built` or `dropped`; text fields may hold Markdown inline code in backticks |

A card is `{id, title, url, summary, area, impact_type, score, sources, tags, interest, interest_tag, hn: {points, url} | null,
via, origin}` (0011): `via` = `[{name, kind: rss | newsletter | hn | lobsters | github}]` (github since 0013), the channels that surfaced the story;
`origin` = `{key, status: followed | new | silent | pending, social, feed?}` or null. Digests before 2026-12-02 have
neither, and the page falls back to `sources`. A digest may carry `source_suggestions`:
`[{origin_key, kind, title, feed_url, site_url, first_suggested, liked: [title]}]`.
A card may carry `quotes`, up to 3 strings from the article that the editor offers as suggestions (0026; the run doesn't
write them yet).
Since 0024 it also carries `follows`, what the run did with every Follow click still on the page:
`[{origin_key, title, requested_at, status: followed | failed | dropped, note?}]`; the page reads a
suggestion's state from the newest digest.
Newer digests also carry `tail` (0012): the rest of the run, capped at `thresholds.tail_max`, as
`[{id, title, url, published, via, hn, area?, impact_type?, score?, tags?, summary?}]` (the optional fields only on
stories Claude classified). `stats.tail` and `stats.tail_total` count it before and after the cap. Opens and votes on
tail stories use the same `events` and `votes` docs; seen is not recorded for them.
Seen means at least 60% of the story was on screen for 1.5 s. Opens are link clicks or `o`.

The page redraws from scratch on every database change. The open editor's element is built once and moved into each
redraw, and drafts live in memory until reload, so nothing typed is lost to a redraw or a failed save.

Access rule: everyone with access reads, only the owner writes (`{"db": {"rules": [{"path": "", "read": "view", "write": "owner"}]}}`).

## Features

Channel badges (RSS / NL / HN) and a "not followed" / "feed silent" marker per story, an "Everything else"
section with the rest of the run (filter box, area chips, rank/newest sort, paged 60 at a time; `/` focuses the filter),
and a "Sources to consider" list at the end, each with a Follow button (0024). An "Ideas" view (`#ideas`, the header button) shows the FE demo ideas
as a table with status filters (0018). Date picker with previous/next, jump to the newest digest when the page regains focus (not while an editor is open), keyboard shortcuts
(`j`/`k` move, `n`/`p` jump to the next/previous section, `h` or `s` like, `l` dislike, `o` or `v` open,
`q` quote, `c` note), vote toggles, opened stories dimmed, light and dark themes.
Quote and note links sit in the footer of liked, hovered and selected stories and open an inline editor (0026):
Cmd/Ctrl+Enter saves, Esc closes and keeps the draft, Cancel discards it. Saving likes the story.
