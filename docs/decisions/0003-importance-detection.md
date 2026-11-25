# 0003: Detecting important news

Date: 2026-11-25 · Status: proposed (v0 rules, to be tuned with feedback)

## Problem
Scoring by popularity alone is wrong. Coverage density differs a lot by area: frontend has about 15 newsletters in the
feed list, while AI, Rust and mobile have 1–2 each. "Appears in N newsletters" therefore works for frontend but
is blind elsewhere.

## Unit of scoring: the story, not the item
- Canonicalize URLs: resolve newsletter tracking redirects (Cooperpress `/link/...`, Substack, beehiiv), strip
  `utm_*` and other tracking params, normalize host and trailing slash.
- Cluster items into stories by canonical URL first, then by an entity key (`project + version`, `spec feature`,
  `company + event`) extracted by the LLM. That way a release post and its coverage land in one story.
- A story spans days. Weeklies lag primary sources by 1–7 days, so stories stay open for a **10-day window**.

## Signals
1. **Independent corroboration**. Count distinct *publishers*, not feeds. Group feeds that share editors:
   - Cooperpress: JavaScript Weekly, Frontend Focus (ex-HTML5 Weekly), Node Weekly, React Status → **one vote**.
   - The same newsletter subscribed twice (Pragmatic Engineer ×3, newsletter + RSS mirrors) → one vote.
   - The publisher map lives in config, next to the tiers.
2. **Primary-source authority**. Official release notes, project blogs, standards bodies (TC39, W3C/WHATWG, browser
   release notes, Interop/Baseline), and vendor announcements (React, Vercel, Node, Rust, Swift, Android, OpenAI,
   Anthropic, Google). A primary source by itself is a candidate, not a guarantee.
3. **Impact-type prior** (LLM classification): major or breaking release, deprecation or removal, security incident
   or supply-chain attack, standard shipping across engines, license or governance change, acquisition or shutdown of
   a widely used tool, model or platform launch. Routine posts, tutorials and listicles get a low prior.
4. **External attention**. Used mainly where newsletter density is low:
   - Hacker News (Algolia API: front page, points and comments, velocity). Reachable from the Mac VM.
   - Lobsters (`/hottest.json`, tags such as `rust`, `ai`, `mobile`, `web`). Reachable.
   - GitHub releases and star velocity for a watchlist of key repos (API reachable; rate limits apply).
   - Reddit returns 403 without OAuth, and Bluesky search returns 403 unauthenticated. Both are deferred to the
     self-hosted service with proper auth. X is out of scope (paid/closed).
5. **Personal interest**: empty at start, learned from digest feedback (0005). It re-ranks stories but never hides
   one that is clearly important.

## Scoring v0 (rule-based, transparent)
```
score = w_corr * independent_publishers        # weighted per area by coverage density
      + w_auth * has_primary_source
      + w_type * impact_prior                   # 0..1 from the classifier
      + w_ext  * log1p(hn_points + lobsters_score)
      + w_int  * interest_match                 # 0 until the profile exists
```
- Area-normalized corroboration: in sparse areas a single newsletter plus HN traction counts as much as
  three frontend newsletters.
- Every scored story's features are logged to a JSONL file, so the weights can be fit to feedback later.
  The rules are a stopgap; the logged features are the long-term asset.

## Scoring v0.1 (implemented 2026-11-25, supersedes the additive formula above)
The first run showed additive scoring lets heavy corroboration carry off-topic posts. Impact now gates:
```
base  = 1.5 * min(publishers / density, 3) + 1.0 * primary + 1.5 * min(log10(1 + hn + lobsters) / 3, 1)
score = 2.0 * impact + base * (0.2 + 0.8 * impact)
```
`density` = 3 when any corroborating source is a t1 frontend feed, else 1. The density follows where the coverage
comes from, not the story's area. Thresholds: frontend sections ≥ 2.0, outside frontend ≥ 2.0 (top 8).

## Digest shape (follows from the lag)
- **New today**: fresh primary sources and high-impact items with a provisional score.
- **Confirmed this week**: stories whose corroboration crossed the threshold since the last digest.
- **Outside frontend**: the top N from other areas, mostly via external attention plus impact type.

## Cost control
Run cheap filters (tier, keyword gate, `published` window, dedupe) before the LLM. Only clustered candidates get
entity extraction and classification, and only the top stories get summarized.
