# 0026: A website of liked articles, with quotes and notes

Date: 2026-12-30 · Status: proposed (not built yet)

## Context
- Li wants a small website of the articles liked on the digest page, each with an optional quote and note, grouped by
  day, with tags and search. The full spec with mockups is a Claude Doc: https://claude.ai/artifact/H6mWiYCDhXxuHS3qB2LHot
- The digest page is a claude.ai artifact. A website can't read its database, and the page can't open articles.
- The `myreader` D1 database holds Li's reading history, votes and newsletter items.

## Decision
Agreed by Li on 2026-12-30:
- **Private first.** The site sits behind Cloudflare Access and becomes public only when Li says so.
- **The weekday run is the only link** between the digest page and the site. No connector.
- **Sonnet prepares quote suggestions in the run**, up to 3 per main story, each checked word for word against the
  article.
- **Address**: `likes.xuli.dev`. `xuli.dev` and `www.xuli.dev` redirect to it with a 302, because `xuli.dev` gets its own
  page later as a separate project. Mail records on `xuli.dev` and `n.xuli.dev` are not touched.
- **Stories already liked** go on the site as links with tags.

Design choices in the spec:
- **Editor on the digest page**: nothing renders until Li opens it with a link, `q` (quote) or `c` (note). One quote (up
  to 400 characters) and one note per story, and a "Keep off the site" flag. Saving likes the story if it wasn't liked.
- **`annotations/<story_id>`** in the page's database: `{story_id, digest_date, title, url, quote, quote_source: typed |
  suggested | null, note, hidden, updatedAt}`. The run copies it to an `annotations` table in `myreader`.
- **A separate D1 database, `myreader-likes`**, holds only what the site shows (`likes`, `like_tags`, an FTS5 index), so
  the web-facing Worker never has access to `myreader`. The run rebuilds it from the latest votes and annotations.
- **Stack** (Li's choice): TanStack Start, React with Server Components, CSS modules, one Cloudflare Worker, in `site/`.
- **Summaries stay off the site.** It shows only the author's words and Li's.

## Consequences
- An un-liked or hidden story leaves the site at the next run. Its quote and note stay in `myreader`.
- Short quoted passages are stored, an exception to "never store article text" (0017). Full article text still isn't.
- Quote suggestions cost roughly $4 a month (estimate: about 12 stories a day at Sonnet 5.6 prices).
- TanStack calls its Server Components support experimental, so versions are pinned and its use stays in one file.
- `CLAUDE.md` rules and `cloud.json` change with the tasks that need them: the quote exception, the second database.
