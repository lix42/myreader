# 0016: Email newsletters, the fetcher's second channel

Date: 2026-12-08 · Status: accepted (Li, 2026-12-08), receiving on `n.xuli.dev`. Builds on
0012's "next channels" list and 0011's newsletter rows. Does not change 0009's rule on copyrighted text in D1.

## Context
- Li's channel order (0012): RSS, then **email newsletters**, then social, then sites without RSS. RSS v1 runs in
  shadow mode (0012, 0014).
- Today newsletters reach us only through Feedbin's newsletter address. Feedbin stores each issue as an entry whose
  `content` is the email's HTML, under a pseudo feed URL `http://<sender-domain>?<40 hex>` per sender (0011).
- They matter: the registry has 137 newsletters, 44 of them live on 2026-12-08 (34 active, 10 slow), and the curated
  ones (Cooperpress, This Week In React, CSS Weekly, TLDR, ui.dev, Substack essays) carry much of the frontend signal.
- `pipeline.py extract` already turns a newsletter's HTML into link blocks: essay detection, `skip_*` filters, tracker
  decoding and resolution, all tuned over months. Rewriting that in TypeScript would split the logic in two.
- Li's personal mail is on Fastmail and Gmail. Their apex domains' MX records must not change.
- Cloudflare Email Routing hands inbound mail to a Worker's `email()` handler, up to 25 MiB a message. It can be
  enabled on a **subdomain** of a zone in the account; its MX records then sit on the subdomain only. A Worker can
  `forward()` a message to any **verified** destination address.

## Decision (proposed)
- **Address**: Email Routing on a subdomain of a zone already on Cloudflare (for example `n.<domain>`; Li picks), one
  routing rule for a hard-to-guess address such as `reader-<random>@n.<domain>`, routed to the fetcher Worker. A
  second address can be added later and the old one retired if it leaks to spammers.
- **Receiver**: an `email()` handler in the existing `myreader-fetcher` Worker (`fetcher/src/channels/email.ts`), as
  0012 planned. One deployment, the same D1 code, deployed from CI on merge (0014).
- **What it stores**: the receiver does **not** extract links. It keeps the issue for `pipeline.py` to extract, as
  Feedbin does today:
  - the HTML body (or the text body wrapped in `<pre>` when there is no HTML) in a new private R2 bucket
    `myreader-mail`, key `mail/<yyyy-mm-dd>/<item_id>.html`, with tracking pixels and `<script>` stripped. Raw MIME
    is not kept.
  - one `fetched_items` row with `kind = 'newsletter'`: title = subject, author = sender name, published = `Date`
    header (or receipt time), url = the issue's web version when the email has a "view in browser" link, snippet = the
    first 300 characters of text, guid = `Message-ID`. Same table and the same no-full-content rule as RSS.
  - R2 objects expire after `fetcher.retention_days` (30) through a **bucket lifecycle rule**, so no code or person
    deletes them by hand.
- **Which source**: the sender identity is `List-Id` when present, else the `From` address. `source_id` is
  `s_` + hash of it, computed the same way in TypeScript and in `sources.py`. The Worker never writes `sources`.
  `sources.py sync` registers a newsletter it hasn't seen as `kind = 'newsletter'`, `channel = 'self'`,
  `feed_url = 'mailto:<sender>'`, `status = 'unchecked'`, so Li's tiering and follow flow stay where they are.
- **What it refuses**: messages that fail both SPF and DKIM (read from `Authentication-Results`) and messages over 5 MB
  are dropped with a log line. Unknown senders are still stored, because that is what a fresh sign-up looks like.
- **Sign-up confirmations**: a message whose subject or body asks to confirm or verify a subscription is stored with
  `meta.confirm` on the sender's `fetch_state` row and listed by `selffetch.py status`. During the pilot the same
  mail is forwarded to Feedbin, so Li sees and clicks it there as today; a "Confirm these sign-ups" strip on the
  digest page comes with the cutover. Nothing ever follows a confirmation, unsubscribe, preference or account link
  (CLAUDE.md hard rule). Li clicks it.
- **Shadow mode, without subscribing twice**: during the trial the Worker also `forward()`s every message to Li's
  Feedbin newsletter address (verified once as an Email Routing destination; the verification mail shows up as a
  Feedbin entry for Li to open). Feedbin keeps getting every issue, so today's digest doesn't change, and
  `selffetch.py compare` gets a newsletter mode: issues per sender seen by each side, and the link set `extract`
  yields from each.
- **Pipeline read path** (at cutover, not before): `pipeline.py fetch` reads `fetched_items` where
  `kind = 'newsletter'` plus their R2 bodies, and writes them to `entries.jsonl` in Feedbin's entry shape
  (`content` = the HTML, `url` = a `self-newsletter:<item_id>` marker). `entry_items` treats that marker like the
  Feedbin newsletter URL. Everything after `extract` is unchanged.

## Rollout
1. **Li, setup** (dashboard, about 10 minutes): pick the zone and subdomain, enable Email Routing on it, create the
   rule's address, verify the Feedbin newsletter address as a destination, create bucket `myreader-mail` with a
   30-day lifecycle rule. Add the bucket to `cloud.json`.
2. **Build** (one PR): migration `0004` is not needed (the tables already carry `kind` and `meta`). The PR adds
   `channels/email.ts` with MIME parsing (`postal-mime`), the R2 binding, `signals.json` → `fetcher.email`, tests on
   fixture emails, and the `sources.py` and `selffetch.py` changes. Merge deploys it.
3. **Pilot** (one to two weeks): Li re-subscribes 5 to 10 newsletters to the new address and unsubscribes the
   Feedbin address from them. Suggested set: JavaScript Weekly, Frontend Focus, React Status, Node Weekly (one
   publisher), This Week In React, CSS Weekly, TLDR, and one Substack essay newsletter (The Pragmatic Engineer). Watch `selffetch.py compare`.
4. **Cutover**: `pipeline.py fetch` reads self-received newsletters; the Worker stops forwarding to Feedbin. Li moves
   the remaining live newsletters over in batches; `follow-source` signs new ones up with the new address.
5. Newsletters that are still on Feedbin keep working the whole time.

## Alternatives considered
- **Extract links in the Worker** and store only link rows. Keeps no newsletter bodies at all, but duplicates
  `extract` in TypeScript and loses the ability to re-extract after a filter fix. Rejected for now; R2 retention
  bounds what is kept.
- **A Fastmail masked address, pulled over JMAP** by the cron. No DNS change and Fastmail's spam filtering, but it
  puts a token for Li's personal mailbox into the Worker and turns that mailbox into a datastore.
- **Keep newsletters on Feedbin** until RSS cutover is done. Lowest effort; leaves the Feedbin dependency in place for
  the channel that carries the most signal.

## Consequences
- The fetcher becomes a writer of one R2 bucket (`myreader-mail`), next to its two D1 tables. CLAUDE.md's Cloudflare
  rule gets the bucket id through `cloud.json`.
- Re-subscribing is manual and per newsletter. Some publishers (paid Substacks, Cooperpress) tie the subscription to
  an address; switching may need a new sign-up.
- The address is effectively a secret; it never goes in the repo, the digest page or logs. Only the Email Routing
  rule names it, so nothing else reaches the handler. Li's Feedbin newsletter address is a Worker secret
  (`FEEDBIN_FORWARD_TO`); without it the Worker doesn't forward.
- Settled 2026-12-08: subdomain `n.xuli.dev` (xuli.dev's own mail stays on Fastmail; it has no wildcard MX), 30-day
  R2 retention. Still open: whether to also accept a forwarded copy from Gmail for newsletters that only go there.
- Built (PR after #11): `fetcher/src/channels/email.ts` (parsing, pure), `fetcher/src/mail.ts` (forward, store),
  `sources.py merge_self_newsletters` (registry rows from the fetcher's newsletter `fetch_state`), `selffetch.py
  status` (email section). Setup steps are in `fetcher/README.md`.

## Amendment, 2026-12-10: sign-up confirmations for followed newsletters are clicked by the run
- Li asked for sign-ups to be confirmed for them, now and later. The weekday run gets step 1b, `sources.py confirm`:
  for each confirmation the receiver flagged, it clicks the confirm link **only** when the sender matches a newsletter
  Li follows (a live registry newsletter) or asked to follow (a `pending` row from `follow-source`), by name, sender
  domain or List-Id. Shared mail hosts (substack.com, ...) never match on domain alone.
- Any other sender is listed in the run report for Li and never clicked, so signing the address up for spam doesn't
  get it confirmed. The link chosen must be https, read as a confirm link, and match none of the unsubscribe,
  preference, share or account patterns; nothing else in the email is followed. A confirmation is handled once (noted
  on the sender's registry row), and a page that needs a form POST is left for Li.
- This replaces "Li clicks it" above for followed newsletters only. The Worker still never follows links.

## Amendment, 2026-12-10: the first issue of each new newsletter is checked by hand
- Li asked for a regular check that the parser reads each newly subscribed newsletter right. Weekday run step 3b,
  `sources.py parse-check`: for every sender received by email whose first real issue (not a confirmation) hasn't
  been checked, it prints extract's result and saves the email HTML; the run's Claude reads the HTML, lists the story
  links itself, compares, records the verdict on the sender's row (`parse-checked ...` in `note`) and reports it.
  Mismatches get a parser fix with a test on a `claude/` branch. Later issues are not rechecked.
- `entry_items` now accepts issues received by email (`self_issue_entry`, URL `self-newsletter:<item_id>`), which the
  cutover task also needs.

## Amendment, 2026-12-30: a new sender takes over the pending row
- A newsletter registered with `add-newsletter` stayed `pending` when its issues came by email, because `sync` only
  linked Feedbin subscriptions. Now, when `sync` registers a new sender, it looks for a pending row that
  `confirm_match` pairs with it (by name first, then domain or List-Id). The sender's row takes the title, tier, site,
  origin and note Li gave, and the pending row is closed (`unsubscribed`, with a note naming the sender's row).
- `confirm` runs after `sync`, so it also accepts the closed row as Li's request for that sender. Otherwise closing it
  would stop the run from clicking the sign-up confirmation.
- Only a new sender row takes over. A known sender on the same domain must not close a request for another newsletter.
- While issues are still forwarded to Feedbin, `sync` may link the pending row to the Feedbin copy first. The
  newsletter then has a Feedbin row and an email row, like the other pilot newsletters, until the email cutover.
