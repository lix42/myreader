// The email() handler's work (docs/decisions/0016): forward to Feedbin while the pilot runs, then store the issue.
// Writes the issue's HTML to R2 and one fetched_items row plus the sender's fetch_state row. Never writes `sources`
// (sources.py registers new senders) and never follows a link in a message.
import { failsAuth, parseIssue, type ParsedIssue } from "./channels/email";
import type { FetcherConfig } from "./config";
import { itemId } from "./poll";
import { saveFetch, type FetchState, type ItemRow } from "./store";
import { isoNow, sha1Hex } from "./text";

/** What the receiver needs from Cloudflare's ForwardableEmailMessage. */
export interface InboundMessage {
  readonly from: string;
  readonly to: string;
  readonly rawSize: number;
  readonly raw: ReadableStream<Uint8Array>;
  forward(rcptTo: string, headers?: Headers): Promise<unknown>;
}

export interface MailDeps {
  db: D1Database;
  bucket: Pick<R2Bucket, "put">;
  now: Date;
  cfg: FetcherConfig;
  /** Li's Feedbin newsletter address, a verified Email Routing destination. Unset: no forwarding. */
  forwardTo?: string | undefined;
}

export type MailOutcome =
  | { event: "mail"; result: "stored"; source_id: string; item_id: string; sender: string; confirm: boolean; forwarded: boolean }
  | { event: "mail"; result: "duplicate" | "dropped"; reason: string; sender?: string; forwarded: boolean };

/** Same scheme as sources.py's ids, seeded with the sender, so one newsletter keeps one source_id. */
export async function newsletterSourceId(sender: string): Promise<string> {
  return "s_" + (await sha1Hex("mailto:" + sender)).slice(0, 10);
}

export function r2Key(prefix: string, firstSeenAt: string, id: string): string {
  return `${prefix}${firstSeenAt.slice(0, 10)}/${id}.html`;
}

const FAR_FUTURE = "9999-12-31T00:00:00Z"; // newsletters are never polled; the cron only picks cfg.kinds

export async function receive(msg: InboundMessage, deps: MailDeps): Promise<MailOutcome> {
  const { cfg } = deps;
  const ecfg = cfg.email;
  const now = isoNow(deps.now);

  // Forward first: during the pilot Feedbin is still what the digest reads, so it must get the message even if
  // parsing or storing it fails below.
  let forwarded = false;
  if (deps.forwardTo) {
    try {
      await msg.forward(deps.forwardTo);
      forwarded = true;
    } catch (e) {
      console.log(JSON.stringify({ event: "mail_forward_failed", error: String((e as Error)?.message ?? e).slice(0, 200) }));
    }
  }

  if (msg.rawSize > ecfg.max_bytes) return { event: "mail", result: "dropped", reason: `over ${ecfg.max_bytes} bytes`, forwarded };
  const raw = new Uint8Array(await new Response(msg.raw).arrayBuffer());
  let issue: ParsedIssue;
  try {
    issue = await parseIssue(raw, ecfg, cfg.snippet_chars, now);
  } catch (e) {
    return { event: "mail", result: "dropped", reason: `unparseable: ${String((e as Error)?.message ?? e).slice(0, 120)}`, forwarded };
  }
  if (ecfg.require_auth && failsAuth(issue.auth)) {
    return { event: "mail", result: "dropped", reason: `auth spf=${issue.auth.spf} dkim=${issue.auth.dkim}`, sender: issue.sender, forwarded };
  }

  const sourceId = await newsletterSourceId(issue.sender);
  const id = await itemId(sourceId, issue.messageId);
  const known = await deps.db.prepare("SELECT 1 AS x FROM fetched_items WHERE item_id = ?").bind(id).first();
  if (known) return { event: "mail", result: "duplicate", reason: "message already stored", sender: issue.sender, forwarded };

  await deps.bucket.put(r2Key(ecfg.r2_prefix, now, id), issue.html, { httpMetadata: { contentType: "text/html; charset=utf-8" } });

  const prev = await deps.db.prepare("SELECT fetches, last_entry_at, meta FROM fetch_state WHERE source_id = ?").bind(sourceId)
    .first<{ fetches: number; last_entry_at: string | null; meta: string | null }>();
  const prevMeta = prev?.meta ? (JSON.parse(prev.meta) as Record<string, unknown>) : {};
  const meta = {
    ...prevMeta,
    sender: issue.sender,
    list_id: issue.listId,
    from: issue.fromAddress,
    name: issue.senderName ?? prevMeta.name ?? null,
    ...(issue.confirm ? { confirm: { item_id: id, subject: issue.subject, at: now } } : {}),
  };
  const item: ItemRow = {
    item_id: id, source_id: sourceId, kind: "newsletter", guid: issue.messageId, url: issue.webUrl, title: issue.subject,
    author: issue.senderName, snippet: issue.snippet, published: issue.published, first_seen_at: now, baseline: 0,
  };
  const newest = prev?.last_entry_at && prev.last_entry_at > (issue.published ?? "") ? prev.last_entry_at : issue.published;
  const state: FetchState = {
    source_id: sourceId, kind: "newsletter", url: "mailto:" + issue.sender, final_url: null, etag: null, last_modified: null,
    meta: JSON.stringify(meta), next_fetch_at: FAR_FUTURE, last_fetch_at: now, last_ok_at: now, last_http: 200,
    last_error: null, errors: 0, last_new: 1, last_entry_at: newest, fetches: (prev?.fetches ?? 0) + 1, not_modified: 0,
  };
  await saveFetch(deps.db, state, [item]);
  return { event: "mail", result: "stored", source_id: sourceId, item_id: id, sender: issue.sender, confirm: issue.confirm, forwarded };
}
