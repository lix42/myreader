---
title: Launch the site privately on likes.xuli.dev
status: todo
deps: [likes-site]
summary: CI deploy, custom domain, two redirects, Cloudflare Access sign-in, and the first copy of existing likes (0026)
---
# Launch the site privately on likes.xuli.dev

## Goal

Li can sign in at likes.xuli.dev and see every liked article. Nobody else can.

## Design

- A deploy workflow for `site/` like the fetcher's (0014), checking the D1 id against `cloud.json`.
- Turn on Cloudflare Access for the whole Worker, previews included, before the domain is attached. Allow only Li's email.
- Custom domain `likes.xuli.dev`. Check whether the CI token may attach it; if not, Li adds it in the dashboard.
- One redirect rule: `xuli.dev` and `www.xuli.dev` to `likes.xuli.dev`, 302. Both names were already proxied on 2026-12-30, so no DNS change is needed. Never touch the mail records, and never press Cloudflare's "fix records" button on `xuli.dev`.

Every step here changes production, so each needs Li's go-ahead.

## How to Verify

Signed out, all three addresses and the `workers.dev` and preview URLs end at the sign-in page. Signed in, the count matches the current likes. The MX records of `xuli.dev` and `n.xuli.dev` are the same before and after.
