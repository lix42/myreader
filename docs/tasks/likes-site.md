---
title: Build the liked articles site
status: todo
deps: [likes-data-sync]
summary: "TanStack Start app in site/: list by day, tags, search and the design system, on local sample data (0026)"
---
# Build the liked articles site

## Goal

The site works locally as in the spec's mockups: likes by day, tags, search, light and dark.

## Design

New `site/` folder: TanStack Start, React Server Components, CSS modules, D1.

- Routes: `/` with `tag`, `q` and paging in the address (30 days with likes at a time), and `/tags`.
- A server function queries D1 and returns the rendered list. The search box is the only client component, and search works without JavaScript by pressing Enter.
- Search matches word beginnings, highlights matches and keeps the day grouping. Quote the user's words before passing them to FTS5 `MATCH`.
- Tokens, type and components as in the spec's design system section. Self-host IBM Plex Sans and Serif.
- The accent is pink (`#d61f72` light, `#ff8fbf` dark). Li wants a little more of it than the mockups show: settle where on the working page with Li, not in the spec, which is no longer updated.
- Titles, quotes and notes render as plain text; link only `https` URLs. The Worker never writes.
- Keep Server Component calls in one file and pin exact versions.

Tested on 2026-12-30 with Start 1.170.3, React 19.3.1, Vite 8.4.6, `@vitejs/plugin-rsc` 0.5.41 and `@cloudflare/vite-plugin` 2.2.3: it needs `cloudflare({ viteEnvironment: { name: 'ssr', childEnvironments: ['rsc'] } })`, and the Cloudflare plugin reads `cloudflare.config.ts`, not `wrangler.jsonc`.

## How to Verify

Type check and tests run in CI. A browser test covers tag, search, the two combined, no results, and search with JavaScript off. Screenshots at desktop and phone width match the mockups in both themes apart from the extra pink, Li has approved the accent, and text contrast meets WCAG AA.
