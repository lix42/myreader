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

/** How far local time in `tz` is ahead of UTC at `t`, in ms. */
function tzOffsetMs(t: number, tz: string): number {
  const parts = new Intl.DateTimeFormat("en-US", { timeZone: tz, hourCycle: "h23", year: "numeric", month: "numeric",
    day: "numeric", hour: "numeric", minute: "numeric", second: "numeric" }).formatToParts(t);
  const p = (type: string) => Number(parts.find((x) => x.type === type)!.value);
  return Date.UTC(p("year"), p("month") - 1, p("day"), p("hour"), p("minute"), p("second")) - Math.floor(t / 1000) * 1000;
}

/** The next time after `now` that active feeds are refreshed for the digest run (0027); null if no weekday is set. */
export function nextPrerun(now: Date, cfg: FetcherConfig): Date | null {
  const { tz, start, weekdays } = cfg.prerun;
  const [hh, mm] = start.split(":").map(Number) as [number, number];
  const today = new Date(now.getTime() + tzOffsetMs(now.getTime(), tz)); // local date in its UTC fields
  for (let d = 0; d <= 7; d++) {
    const local = Date.UTC(today.getUTCFullYear(), today.getUTCMonth(), today.getUTCDate() + d, hh, mm);
    if (!weekdays.includes(new Date(local).getUTCDay())) continue;
    // The offset depends on the answer, so correct twice: the first guess can be on the other side of a DST change.
    const guess = local - tzOffsetMs(local, tz);
    const at = local - tzOffsetMs(guess, tz);
    if (at > now.getTime()) return new Date(at);
  }
  return null;
}

/**
 * When to poll next: after the source's interval, except that a healthy active feed never skips the refresh before the
 * digest run (0027). A poll due later moves up to it; one due less than active_min before it waits for it, so the feed
 * isn't polled twice within that time. Failing feeds keep their backoff, and Retry-After wins.
 */
export function nextFetchAt(now: Date, i: ScheduleInput, cfg: FetcherConfig): Date {
  const next = new Date(now.getTime() + intervalHours(i, cfg) * 3600_000);
  if (i.status !== "active" || i.errors > 0 || i.retryAfterS) return next;
  const prerun = nextPrerun(now, cfg);
  return prerun && next.getTime() > prerun.getTime() - cfg.interval_hours.active_min * 3600_000 ? prerun : next;
}
