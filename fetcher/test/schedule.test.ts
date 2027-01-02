import { describe, expect, it } from "vitest";
import { CONFIG } from "../src/config";
import { baseIntervalHours, intervalHours, jitter, nextFetchAt, nextPrerun, type ScheduleInput } from "../src/schedule";

describe("schedule", () => {
  it("polls active feeds at a fraction of their posting gap, within bounds", () => {
    expect(baseIntervalHours("active", 1, CONFIG)).toBe(6);      // daily poster: every 6 h
    expect(baseIntervalHours("active", 0.05, CONFIG)).toBe(1);   // very busy: floor 1 h
    expect(baseIntervalHours("active", 30, CONFIG)).toBe(12);    // monthly: ceiling 12 h
    expect(baseIntervalHours("active", null, CONFIG)).toBe(3);
  });
  it("polls quiet feeds less", () => {
    expect(baseIntervalHours("slow", 10, CONFIG)).toBe(12);
    expect(baseIntervalHours("dormant", null, CONFIG)).toBe(72);
    expect(baseIntervalHours("dead", null, CONFIG)).toBe(168);
    expect(baseIntervalHours("unchecked", null, CONFIG)).toBe(6);
  });
  it("backs off exponentially on errors, capped at a week", () => {
    const at = (errors: number) => intervalHours({ sourceId: "s_a", status: "active", cadenceDays: 1, errors }, CONFIG);
    expect(at(1)).toBeGreaterThanOrEqual(12);
    expect(at(2)).toBeGreaterThanOrEqual(24);
    expect(at(10)).toBeLessThanOrEqual(168);
  });
  it("honors Retry-After beyond the cap", () => {
    expect(intervalHours({ sourceId: "s_a", status: "active", cadenceDays: 1, errors: 1, retryAfterS: 86400 * 10 }, CONFIG)).toBe(240);
  });
  it("spreads sources with a stable jitter", () => {
    expect(jitter("s_a")).toBe(jitter("s_a"));
    expect(jitter("s_a")).not.toBe(jitter("s_b"));
    const h = intervalHours({ sourceId: "s_x", status: "active", cadenceDays: 1, errors: 0 }, CONFIG);
    expect(h).toBeGreaterThanOrEqual(6);
    expect(h).toBeLessThanOrEqual(6.6);
  });
});

describe("refresh before the digest run (0027)", () => {
  const prerun = (now: string) => nextPrerun(new Date(now), CONFIG)?.toISOString();
  const next = (now: string, extra: Partial<ScheduleInput> = {}) =>
    nextFetchAt(new Date(now), { sourceId: "s_a", status: "active", cadenceDays: 30, errors: 0, ...extra }, CONFIG).toISOString();
  const FRI = "2026-12-04T16:00:00.000Z"; // 8:00 PST

  it("finds the next weekday 8:00 in Pacific time", () => {
    expect(prerun("2026-12-04T15:59:00Z")).toBe(FRI);
    expect(prerun("2026-12-04T16:00:00Z")).toBe("2026-12-07T16:00:00.000Z"); // Friday's has started: Monday's
    expect(prerun("2026-12-04T05:00:00Z")).toBe(FRI);                        // still Thursday evening in PT
  });
  it("follows daylight saving", () => {
    expect(prerun("2027-03-12T20:00:00Z")).toBe("2027-03-15T15:00:00.000Z"); // PDT starts Sunday the 14th
    expect(prerun("2026-10-30T20:00:00Z")).toBe("2026-11-02T16:00:00.000Z"); // PST starts Sunday the 1st
    const sunday = { ...CONFIG, prerun: { ...CONFIG.prerun, weekdays: [0] } };
    expect(nextPrerun(new Date("2027-03-13T20:00:00Z"), sunday)?.toISOString()).toBe("2027-03-14T15:00:00.000Z");
  });
  it("is off without weekdays", () => {
    const off = { ...CONFIG, prerun: { ...CONFIG.prerun, weekdays: [] } };
    expect(nextPrerun(new Date(FRI), off)).toBeNull();
  });
  it("moves an active feed's poll up to the refresh, or holds one due just before it", () => {
    expect(next("2026-12-04T08:00:00Z")).toBe(FRI);                       // 12 h would be 20:00Z
    expect(next("2026-12-04T14:30:00Z", { cadenceDays: 0.05 })).toBe(FRI); // 1 h would be about 15:30Z
    expect(next("2026-12-04T13:00:00Z", { cadenceDays: 0.05 }) < "2026-12-04T14:07").toBe(true); // well before: as usual
    expect(next(FRI) < "2026-12-05T05:13").toBe(true);                    // after it: the usual 12 h
  });
  it("leaves quiet feeds, failing feeds and Retry-After alone", () => {
    for (const extra of [{ status: "slow" }, { errors: 1 }, { retryAfterS: 86400 }])
      expect(next("2026-12-04T08:00:00Z", extra) >= "2026-12-04T20:00").toBe(true);
  });
});
