// One scheduled run: pick due sources, fetch each, store new items and the source's state, prune old items.
import { parseFeed } from "./channels/rss";
import type { ParsedItem } from "./channels/types";
import type { FetcherConfig } from "./config";
import { conditionalGet, type FetchFn, type GetResult } from "./http";
import { nextFetchAt } from "./schedule";
import { dueReleases, dueSources, knownItemIds, prune, saveFetch, type DueSource, type FetchState, type ItemRow } from "./store";
import { isoNow, sha1Hex } from "./text";

export interface Deps {
  db: D1Database;
  fetch: FetchFn;
  now: Date;
  cfg: FetcherConfig;
  /** Watchlist repos whose releases.atom is polled too (0022); none when absent. */
  releases?: string[];
}

export interface SourceResult {
  source_id: string;
  http: number;
  new: number;
  error: string | null;
}

export async function itemId(sourceId: string, guid: string): Promise<string> {
  return "i_" + (await sha1Hex(sourceId + "\n" + guid)).slice(0, 16);
}

/** First fetch of a source: what's already in the feed is not news. */
function firstSeen(it: ParsedItem, firstFetch: boolean, now: string): { first_seen_at: string; baseline: 0 | 1 } {
  if (!firstFetch) return { first_seen_at: now, baseline: 0 };
  if (it.published && it.published < now) return { first_seen_at: it.published, baseline: 0 };
  return { first_seen_at: now, baseline: 1 };
}

/** Fetch one source and save what changed. Never throws for a feed's own problems; they land in fetch_state. */
export async function pollSource(src: DueSource, deps: Deps): Promise<SourceResult> {
  const { cfg, db } = deps;
  const now = isoNow(deps.now);
  const urlChanged = src.state_url != null && src.state_url !== src.feed_url;
  const fresh = src.state_url == null || urlChanged;
  // After a redirect, fetch the new location directly; a registry change of feed_url starts over.
  const target = !fresh && src.final_url ? src.final_url : src.feed_url;
  const validators = fresh ? { etag: null, lastModified: null } : { etag: src.etag, lastModified: src.last_modified };

  const res: GetResult = await conditionalGet(target, validators, {
    fetch: deps.fetch, timeoutMs: cfg.timeout_s * 1000, maxBytes: cfg.max_bytes, now: deps.now,
  });

  let error = res.error;
  let items: ItemRow[] = [];
  let newest = fresh ? null : src.last_entry_at;
  if (res.status >= 200 && res.status < 300 && res.body != null) {
    const feed = parseFeed(res.body, res.finalUrl, cfg.snippet_chars);
    if (!feed) {
      error = "not a feed (unparseable or HTML)";
    } else {
      const known = await knownItemIds(db, src.source_id);
      // The first successful fetch is the baseline, even after failed attempts: a feed that only starts answering
      // now must not report its whole archive as new (seen 2026-12-05 with LogRocket, SitePoint, Use React Native).
      const firstOk = fresh || src.last_ok_at == null;
      const cutoff = isoNow(new Date(deps.now.getTime() - cfg.retention_days * 86400_000));
            const seen = new Set<string>();
      for (const it of feed.items) {
        if (it.published && (!newest || it.published > newest) && it.published <= now) newest = it.published;
        if (it.published && it.published < cutoff) continue; // old: never stored, so pruning can't make it reappear
        const id = await itemId(src.source_id, it.guid);
        if (known.has(id) || seen.has(id)) continue;
        seen.add(id);
        items.push({ item_id: id, source_id: src.source_id, kind: src.kind, guid: it.guid, url: it.url, title: it.title,
          author: it.author, snippet: it.snippet, published: it.published, ...firstSeen(it, firstOk, now) });
      }
    }
  }

  const ok = error == null && (res.status === 304 || (res.status >= 200 && res.status < 300));
  const errors = ok ? 0 : (fresh ? 0 : src.errors ?? 0) + 1;
  const state: FetchState = {
    source_id: src.source_id,
    kind: src.kind,
    url: src.feed_url,
    final_url: res.finalUrl !== src.feed_url && ok ? res.finalUrl : fresh ? null : src.final_url,
    etag: ok ? res.etag : validators.etag,
    last_modified: ok ? res.lastModified : validators.lastModified,
    meta: null,
    next_fetch_at: isoNow(nextFetchAt(deps.now, {
      sourceId: src.source_id, status: src.status, cadenceDays: src.cadence_days, errors, retryAfterS: res.retryAfterS,
    }, cfg)),
    last_fetch_at: now,
    last_ok_at: ok ? now : fresh ? null : src.last_ok_at,
    last_http: res.status,
    last_error: error,
    errors,
    last_new: items.filter((i) => !i.baseline).length,
    last_entry_at: newest,
    fetches: (fresh ? 0 : src.fetches ?? 0) + 1,
    not_modified: (fresh ? 0 : src.not_modified ?? 0) + (res.status === 304 ? 1 : 0),
  };
  await saveFetch(db, state, items);
  return { source_id: src.source_id, http: res.status, new: state.last_new, error };
}

async function pool<T, R>(xs: T[], n: number, f: (x: T) => Promise<R>): Promise<R[]> {
  const out: R[] = new Array(xs.length);
  let next = 0;
  await Promise.all(Array.from({ length: Math.min(n, xs.length) }, async () => {
    while (next < xs.length) {
      const i = next++;
      out[i] = await f(xs[i]!);
    }
  }));
  return out;
}

export interface RunSummary {
  at: string;
  due: number;
  ok: number;
  not_modified: number;
  failed: number;
  new_items: number;
  pruned: number;
  failures: { source_id: string; http: number; error: string | null }[];
}

export async function runOnce(deps: Deps): Promise<RunSummary> {
  const now = isoNow(deps.now);
  // Releases take at most half the batch, so the registry's feeds still get polled when they all come due together.
  const rel = (await dueReleases(deps.db, now, deps.releases ?? [])).slice(0, Math.floor(deps.cfg.batch / 2));
  const due = [...rel, ...await dueSources(deps.db, now, deps.cfg, deps.cfg.batch - rel.length)];
  const results = await pool(due, deps.cfg.concurrency, async (s) => {
    try {
      return await pollSource(s, deps);
    } catch (e) {
      // A D1 or code error for one source must not stop the others; the source stays due and is retried next run.
      return { source_id: s.source_id, http: -1, new: 0, error: `internal: ${String((e as Error)?.message ?? e).slice(0, 200)}` };
    }
  });
  const pruned = await prune(deps.db, deps.now, deps.cfg);
  const failed = results.filter((r) => r.error);
  return {
    at: isoNow(deps.now),
    due: due.length,
    ok: results.filter((r) => !r.error && r.http !== 304).length,
    not_modified: results.filter((r) => r.http === 304).length,
    failed: failed.length,
    new_items: results.reduce((n, r) => n + r.new, 0),
    pruned,
    failures: failed.map(({ source_id, http, error }) => ({ source_id, http, error })),
  };
}
