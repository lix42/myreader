---
title: Retire the hijacked Ajaxian feed
status: todo
deps: []
summary: The 'Front Page – Ajaxian' feed URL now serves an unrelated enterprise IT news site (~10 posts a day); mark it dead or tier it ignore, with Li's OK
---
# Retire the hijacked Ajaxian feed

## Goal

The 'Front Page – Ajaxian' feed URL now serves an unrelated enterprise IT news site (~10 posts a day); mark it dead or tier it ignore, with Li's OK

## Design

Found 2026-12-08: the registry lists it as active, but its items are enterprise IT news ("AWS re:Invent 2026
conference guide", "Bigeye … governance suite"). Li decides: `tiers.json` ignore, or unsubscribe in Feedbin and let
`sources.py sync` mark it. Either changes the registry or the account, so it needs Li's OK.

## How to Verify

No Ajaxian items reach candidates in the next run, and the fetcher no longer counts it as active.
