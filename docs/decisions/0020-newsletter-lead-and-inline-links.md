# 0020: Newsletter lead stories, and no primary credit for inline links or homepages

Date: 2026-12-16 · Status: accepted. Amends 0003 (pre-score) and the extract step.

## Context
- The 2026-12-16 digest showed "State of JS 2026: Vite overtakes webpack" linking to `https://vite.dev`, with a
  summary of the TanStack Start landing page. JavaScript Weekly #815 led with the survey
  (`2026.stateofjs.com/en-US/`, resolved correctly). Its bullets also linked `vite.dev`, `astro.build` and
  `tanstack.com/start/latest`.
- Those three are on `primary_domains`, so each bare reference link got the +1 primary bonus: pre-score 2.0. The
  report itself scored 1.0 and came 554th of 613 stories. `candidates` keeps the top 100, so the classifier never saw
  it. It merged the three homepage links into one "State of JS" story rooted on vite.dev, and `reader.py` summarized
  one of the pages.
- More generally, about 540 of ~630 stories tie at pre-score 1.0 (one newsletter, not primary). Among them, the cut at
  100 falls by insertion order, not by importance.

## Decision
- **No primary credit for reference links.** A story is primary only through an item that is not a site's bare
  homepage (empty path) and not an inline link. An inline link is a later link in the same newsletter block as an
  earlier kept link (the "Astro and TanStack Start" in one sentence). Homepages cover what block detection misses,
  e.g. a bullet whose first link names a project.
- **Lead story bonus.** Newsletters put their top story first, so each issue's first kept link (after filters and
  resolution) is marked `lead` and gets `thresholds.newsletter_lead_bonus` (0.5) in the pre-score. Sponsors that
  come first get it too. That costs a few candidate slots, and the classifier gives them low impact.
- The final score (`final_score`) is unchanged: `primary` there comes from the same candidate flag, so homepages and
  inline links stop counting there too.

## Consequences
- Replaying the 2026-12-16 data, the State of JS report ranks 90th (pre 1.5) and vite.dev drops to 1.0. All ~23 issue
  leads fit in the 100 candidates.
- Stories whose only link is a vendor homepage lose up to 1.0 of pre-score and final score. That's the intent: a
  homepage isn't news.
- Ranking changes apply from the next run. Already published digests are not republished.
