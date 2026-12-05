// D1 access. The fetcher reads `sources` (written only by sources.py) and writes only `fetch_state` and
// `fetched_items` (migrations/0003_fetcher.sql).
import type { FetcherConfig } from "./config";
import type { Kind } from "./channels/types";
import { isoNow } from "./text";

export interface DueSource {
  source_id: string;
  kind: Kind;
  title: string | null;
  feed_url: string;
  status: string;
  cadence_days: number | null;
  // fetch_state, null on a source's first fetch
  state_url: string | null;
  final_url: string | null;
  etag: string | null;
  last_modified: string | null;
  errors: number | null;
  fetches: number | null;
  not_modified: number | null;
  last_ok_at: string | null;
  last_entry_at: string | null;
}

export interface FetchState {
  source_id: string;
  kind: Kind;
  url: string;
  final_url: string | null;
  etag: string | null;
  last_modified: string | null;
  meta: string | null;
  next_fetch_at: string;
  last_fetch_at: string;
  last_ok_at: string | null;
  last_http: number;
  last_error: string | null;
  errors: number;
  last_new: number;
  last_entry_at: string | null;
  fetches: number;
  not_modified: number;
}

export interface ItemRow {
  item_id: string;
  source_id: string;
  kind: Kind;
  guid: string;
  url: string | null;
  title: string | null;
  author: string | null;
  snippet: string | null;
  published: string | null;
  first_seen_at: string;
  baseline: 0 | 1;
}

const qs = (n: number) => Array.from({ length: n }, () => "?").join(", ");

/** Sources due now: never fetched, past next_fetch_at, or whose registry feed URL changed. Never-fetched first. */
export async function dueSources(db: D1Database, now: string, cfg: FetcherConfig, limit: number): Promise<DueSource[]> {
  const sql = `
    SELECT s.source_id, s.kind, s.title, s.feed_url, s.status, s.cadence_days,
           f.url AS state_url, f.final_url, f.etag, f.last_modified, f.errors, f.fetches, f.not_modified,
           f.last_ok_at, f.last_entry_at
    FROM sources s LEFT JOIN fetch_state f ON f.source_id = s.source_id
    WHERE s.kind IN (${qs(cfg.kinds.length)}) AND s.status IN (${qs(cfg.statuses.length)})
      AND (s.feed_url LIKE 'http://%' OR s.feed_url LIKE 'https://%')
      AND (f.source_id IS NULL OR f.next_fetch_at <= ? OR f.url <> s.feed_url)
    ORDER BY f.next_fetch_at IS NOT NULL, f.next_fetch_at, s.source_id
    LIMIT ?`;
  const r = await db.prepare(sql).bind(...cfg.kinds, ...cfg.statuses, now, limit).all<DueSource>();
  return r.results ?? [];
}

export async function knownItemIds(db: D1Database, sourceId: string): Promise<Set<string>> {
  const r = await db.prepare("SELECT item_id FROM fetched_items WHERE source_id = ?").bind(sourceId).all<{ item_id: string }>();
  return new Set((r.results ?? []).map((x) => x.item_id));
}

const ITEM_COLS = ["item_id", "source_id", "kind", "guid", "url", "title", "author", "snippet", "published", "first_seen_at", "baseline"] as const;
const STATE_COLS = ["source_id", "kind", "url", "final_url", "etag", "last_modified", "meta", "next_fetch_at", "last_fetch_at",
  "last_ok_at", "last_http", "last_error", "errors", "last_new", "last_entry_at", "fetches", "not_modified"] as const;

/** New items and the source's state in one batch (D1 runs a batch as one transaction). */
export async function saveFetch(db: D1Database, state: FetchState, items: ItemRow[]): Promise<void> {
  const ins = db.prepare(`INSERT INTO fetched_items (${ITEM_COLS.join(", ")}) VALUES (${qs(ITEM_COLS.length)}) ON CONFLICT (item_id) DO NOTHING`);
  const upd = STATE_COLS.filter((c) => c !== "source_id").map((c) => `${c} = excluded.${c}`).join(", ");
  const st = db.prepare(`INSERT INTO fetch_state (${STATE_COLS.join(", ")}) VALUES (${qs(STATE_COLS.length)}) ON CONFLICT (source_id) DO UPDATE SET ${upd}`);
  const stmts = items.map((it) => ins.bind(...ITEM_COLS.map((c) => it[c])));
  stmts.push(st.bind(...STATE_COLS.map((c) => state[c])));
  for (let i = 0; i < stmts.length; i += 100) await db.batch(stmts.slice(i, i + 100));
}

/**
 * Drop items past retention. A dated item goes once both its published and first-seen times are past the cutoff;
 * saveFetch never re-inserts dated items that old, so it can't come back as new. Undated items are kept 6x longer,
 * because if one is still in its feed after pruning it would come back as new.
 */
export async function prune(db: D1Database, now: Date, cfg: FetcherConfig): Promise<number> {
  const day = 86400_000;
  const cutoff = isoNow(new Date(now.getTime() - cfg.retention_days * day));
  const undated = isoNow(new Date(now.getTime() - cfg.retention_days * 6 * day));
  const r = await db.prepare(
    `DELETE FROM fetched_items WHERE (published IS NOT NULL AND published < ?1 AND first_seen_at < ?1)
       OR (published IS NULL AND first_seen_at < ?2)`,
  ).bind(cutoff, undated).run();
  return r.meta?.changes ?? 0;
}
