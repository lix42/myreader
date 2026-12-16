# 0021: Lead stories reach the top: chapters fold in, leads count in the final score, survey sites are primary

Date: 2026-12-16 · Status: accepted. Extends 0020; amends 0003 (final score).

## Context
- After 0020, the 2026-12-16 State of JS report would reach the classifier (pre 1.5, 90th), but its final score would
  still be about 2.0 at impact 0.8, around 12th. Li expects a story like this to be top 3.
- Why it stays low: JS Weekly linked the report and four of its chapters, and each became its own story, splitting
  the signal. `stateofjs.com` was not a primary domain, though the survey site is the original source. The lead signal
  only reached the candidate cut, not the final score. Corroboration is one publisher (Cooperpress counts once), so
  0.33 at frontend density 3.

## Decision
- **Chapters fold into the lead.** In the same issue, a link to a page under the lead's URL (`<lead>/…`) takes the
  lead's URL (`folded_from` keeps the original), so it adds titles and snippets to one story.
- **Leads count in the final score.** `thresholds.newsletter_lead_final` (0.5) joins the final score's base, where
  impact gates it like corroboration, primary and attention.
- **Survey sites are primary sources**: `stateofjs.com`, `stateofcss.com`, `stateofhtml.com` join `primary_domains`.
- Not done: weighting newsletter prominence above corroboration so a single-source story can be #1 on day one. That
  would undo 0003. A story like this should climb through "Confirmed this week" as other newsletters pick it up.

## Consequences
- Replaying 2026-12-16: the report ranks 6th of 627 by pre-score (2.5). At impact 0.8 its final score is 3.28, second
  that day behind Safari 27.3 (4.07).
- Every issue's lead gets about +0.1 to +0.5 in the final score, depending on impact. Sponsor leads have low impact,
  so they gain little.
