import { describe, expect, it } from "vitest";
import { CONFIG } from "../src/config";
import { baseIntervalHours, intervalHours, jitter } from "../src/schedule";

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
