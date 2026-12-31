---
title: Add quotes and notes on the digest page
status: done
deps: []
summary: Inline editor for one quote and one note per story, hidden until asked for (0026)
done: "2026-12-30 #34"
---
# Add quotes and notes on the digest page

## Goal

Li can add a quote and a note to a story without leaving the digest page, and sees no text area until asking for one.

## Design

In `page/digest.html`, following the mockup in the [spec](https://claude.ai/artifact/H6mWiYCDhXxuHS3qB2LHot) and the `annotations` shape in [0026](../decisions/0026-liked-articles-site.md):

- Quote and Note links in the footer of liked stories, and of the hovered or selected story. `q` opens the editor on the quote, `c` on the note (`n` is taken by section jumps). Update the shortcut bar.
- The editor opens inside the story, below the tags. Cmd/Ctrl+Enter saves, Esc closes and keeps the draft until reload, Cancel discards it.
- The button reads "Like and save" when the story isn't liked. Tail stories get the editor too.
- Show suggestions from the card's `quotes` list when it has one; the list arrives with `likes-quote-suggestions`.
- Fix first: `render()` rebuilds the DOM on every database change, which would wipe a half-typed note, so keep drafts and focus outside it. `toNewest()` jumps to the newest digest on focus, so skip it while an editor is open.

Update the data contract in `page/README.md`. Publish to the same artifact URL and commit together.

## How to Verify

On the live page: type a note, let another change arrive (vote on a second story), and the draft and cursor stay. Open an older digest, switch tabs and back, and the editor is still there. Save, reload, and the quote and note come back. Check a phone width and dark mode.
