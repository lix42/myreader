// When to poll a source next. Pure: same inputs, same answer, so the scheduler is testable without a clock.
import type { FetcherConfig } from "./config";

export interface ScheduleInput {
  sourceId: string;
  status: string;            // registry status: active | slow | dormant | dead | unchecked
  cadenceDays: number | null; // registry median gap between posts
  errors: number;            // consecutive failures including this fetch
  retryAfterS?: number | null;
}

/** Hours between polls for a healthy source, from its registry status and posting cadence. */
export function baseIntervalHours(status: string, cadenceDays: number | null, cfg: FetcherConfig): number {
  const h = cfg.interval_hours;
  switch (status) {
    case "active":
      if (cadenceDays == null || !(cadenceDays > 0)) return h.active_unknown;
      return Math.min(h.active_max, Math.max(h.active_min, cadenceDays * 24 * cfg.active_cadence_fraction));
    case "slow": return h.slow;
    case "dormant": return h.dormant;
    case "dead": return h.dead;
    default: return h.unchecked;
  }
}

/** Stable 0..1 per source, so polls of many feeds with the same interval spread out instead of bunching up. */
export function jitter(sourceId: string): number {
  let x = 2166136261;
  for (let i = 0; i < sourceId.length; i++) x = Math.imul(x ^ sourceId.charCodeAt(i), 16777619);
  return (x >>> 0) / 0xffffffff;
}

export function intervalHours(i: ScheduleInput, cfg: FetcherConfig): number {
  let h = baseIntervalHours(i.status, i.cadenceDays, cfg);
  if (i.errors > 0) h = Math.min(cfg.max_backoff_hours, Math.max(h, 1) * 2 ** i.errors);
  if (i.retryAfterS && i.retryAfterS > 0) h = Math.max(h, i.retryAfterS / 3600);
  return Math.min(h * (1 + 0.1 * jitter(i.sourceId)), Math.max(cfg.max_backoff_hours, i.retryAfterS ? i.retryAfterS / 3600 : 0));
}

export function nextFetchAt(now: Date, i: ScheduleInput, cfg: FetcherConfig): Date {
  return new Date(now.getTime() + intervalHours(i, cfg) * 3600_000);
}
