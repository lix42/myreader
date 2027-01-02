import { readFileSync } from "node:fs";
import { join } from "node:path";
import { beforeEach, describe, expect, it } from "vitest";
import { CONFIG } from "../src/config";
import type { FetchFn } from "../src/http";
import { runOnce } from "../src/poll";
import { migratedDb, type D1Shim } from "./d1shim";

const fx = (n: string) => readFileSync(join(import.meta.dirname, "fixtures", n), "utf8");
const T0 = new Date("2026-12-04T12:00:00Z");
const hours = (h: number) => new Date(T0.getTime() + h * 3600_000);

type Route = (init: RequestInit | undefined) => Response | Promise<Response>;
function fakeFetch(routes: Record<string, Route>) {
  const calls: { url: string; headers: Record<string, string> }[] = [];
  const f: FetchFn = async (url, init) => {
    calls.push({ url, headers: (init?.headers ?? {}) as Record<string, string> });
    const r = routes[url];
    if (!r) throw new TypeError("fetch failed: no route");
    return r(init);
  };
  return { f, calls };
}
const feed = (body: string, headers: Record<string, string> = {}) => () =>
  new Response(body, { status: 200, headers: { "content-type": "application/rss+xml; charset=utf-8", ...headers } });

function addSource(db: D1Shim, id: string, url: string, extra: Partial<Record<string, string | number | null>> = {}) {
  const r = { source_id: id, kind: "rss", title: id, feed_url: url, channel: "feedbin", status: "active", added_at: "2026-01-01",
    added_via: "feedbin", cadence_days: 1, ...extra };
  const cols = Object.keys(r);
  db.db.prepare(`INSERT INTO sources (${cols.join(",")}) VALUES (${cols.map(() => "?").join(",")})`).run(...(Object.values(r) as (string | number | null)[]));
}
const state = (db: D1Shim, id: string) => db.rows<Record<string, unknown>>("SELECT * FROM fetch_state WHERE source_id = ?", id)[0]!;
const items = (db: D1Shim, id: string) => db.rows<Record<string, unknown>>("SELECT * FROM fetched_items WHERE source_id = ? ORDER BY url", id);

describe("runOnce", () => {
  let db: D1Shim;
  beforeEach(() => {
    db = migratedDb();
  });

  it("only polls RSS sources with a live status and an http(s) feed URL", async () => {
    addSource(db, "s_rss", "https://webkit.org/feed/");
    addSource(db, "s_dead", "https://dead.example/feed", { status: "dead" });
    addSource(db, "s_unsub", "https://gone.example/feed", { status: "unsubscribed" });
    addSource(db, "s_pending", "https://pending.example/feed", { status: "pending" });
    addSource(db, "s_nl", "http://substack.com?" + "a".repeat(40), { kind: "newsletter" });
    addSource(db, "s_social", "https://bsky.app/profile/x", { kind: "social" });
    const { f, calls } = fakeFetch({});
    const s = await runOnce({ db: db.asD1(), fetch: f, now: T0, cfg: CONFIG });
    expect(calls.map((c) => c.url).sort()).toEqual(["https://dead.example/feed", "https://webkit.org/feed/"]);
    expect(s.due).toBe(2);
    expect(s.failed).toBe(2);
  });

  it("does not poll ignored feeds, even ones it polled before", async () => {
    addSource(db, "s_rss", "https://webkit.org/feed/", { tier: "t1_frontend" });
    addSource(db, "s_hijacked", "https://hijacked.example/feed", { tier: "ignore" });
    const xml = feed(fx("rss2.xml"));
    const { f, calls } = fakeFetch({ "https://webkit.org/feed/": xml, "https://hijacked.example/feed": xml });
    await runOnce({ db: db.asD1(), fetch: f, now: T0, cfg: CONFIG });
    expect(calls.map((c) => c.url)).toEqual(["https://webkit.org/feed/"]);

    db.db.prepare("UPDATE sources SET tier = 'ignore' WHERE source_id = 's_rss'").run();
    const s = await runOnce({ db: db.asD1(), fetch: f, now: hours(48), cfg: CONFIG });
    expect(s.due).toBe(0);
    expect(calls).toHaveLength(1);
  });

  it("first fetch: stores recent items with their published time, skips old ones, marks undated as baseline", async () => {
    addSource(db, "s_webkit", "https://webkit.org/feed/");
    addSource(db, "s_josh", "https://example.dev/atom.xml");
    const { f } = fakeFetch({
      "https://webkit.org/feed/": feed(fx("rss2.xml"), { etag: '"v1"', "last-modified": "Wed, 02 Dec 2026 18:00:00 GMT" }),
      "https://example.dev/atom.xml": feed(fx("atom.xml")),
    });
    const s = await runOnce({ db: db.asD1(), fetch: f, now: T0, cfg: CONFIG });
    expect(s).toMatchObject({ due: 2, ok: 2, failed: 0, new_items: 3 });

    const w = items(db, "s_webkit");
    expect(w.map((i) => i.title)).toEqual(["WebKit Features in Safari 27.2 & more", "Release Notes for Safari Technology Preview 999"]);
    expect(w[1]).toMatchObject({ first_seen_at: "2026-12-02T18:00:00Z", baseline: 0, kind: "rss", author: "Jon Davis" });
    expect(String(w[1]!.snippet)).not.toContain("Full content"); // content:encoded is never stored

    const j = items(db, "s_josh");
    expect(j.find((i) => i.title === "No date")).toMatchObject({ baseline: 1, first_seen_at: "2026-12-04T12:00:00Z" });

    const st = state(db, "s_webkit");
    expect(st).toMatchObject({ last_http: 200, errors: 0, etag: '"v1"', fetches: 1, last_new: 2, last_entry_at: "2026-12-02T18:00:00Z",
      url: "https://webkit.org/feed/", final_url: null });
    expect(st.next_fetch_at).toBe("2026-12-04T16:00:00Z"); // a daily poster's 6 h, moved up to 8:00 PT (0027)
  });

  it("polls the watchlist repos' releases.atom as kind release, at most half a batch per run (0022)", async () => {
    addSource(db, "s_webkit", "https://webkit.org/feed/");
    const atom = (repo: string) => feed(`<?xml version="1.0"?><feed xmlns="http://www.w3.org/2005/Atom">
      <entry><id>tag:github.com,2008:Repository/1/v19.2.0</id><updated>2026-12-03T18:00:00Z</updated>
      <link rel="alternate" type="text/html" href="https://github.com/${repo}/releases/tag/v19.2.0"/><title>19.2.0</title>
      <content type="html">&lt;p&gt;Notes&lt;/p&gt;</content></entry></feed>`, { "content-type": "application/atom+xml; charset=utf-8" });
    const repos = Array.from({ length: CONFIG.batch }, (_, i) => `o/r${i}`);
    const routes: Record<string, Route> = { "https://webkit.org/feed/": feed(fx("rss2.xml")) };
    for (const r of repos) routes[`https://github.com/${r}/releases.atom`] = atom(r);
    const { f } = fakeFetch(routes);
    const s1 = await runOnce({ db: db.asD1(), fetch: f, now: T0, cfg: CONFIG, releases: repos });
    expect(s1).toMatchObject({ due: CONFIG.batch / 2 + 1, failed: 0 }); // the registry feed still gets its turn
    expect(items(db, "gh:o/r0")[0]).toMatchObject({ kind: "release", title: "19.2.0", published: "2026-12-03T18:00:00Z",
      url: "https://github.com/o/r0/releases/tag/v19.2.0", baseline: 0 });
    expect(state(db, "gh:o/r0")).toMatchObject({ kind: "release", url: "https://github.com/o/r0/releases.atom", last_http: 200 });
    const s2 = await runOnce({ db: db.asD1(), fetch: f, now: hours(0.2), cfg: CONFIG, releases: repos });
    expect(s2.due).toBe(CONFIG.batch / 2); // the rest of the watchlist
    expect((await runOnce({ db: db.asD1(), fetch: f, now: hours(0.4), cfg: CONFIG, releases: repos })).due).toBe(0);
  });

  it("is not due again until next_fetch_at, then sends validators and handles 304", async () => {
    addSource(db, "s_webkit", "https://webkit.org/feed/");
    let status = 200;
    const { f, calls } = fakeFetch({
      "https://webkit.org/feed/": () => status === 304 ? new Response(null, { status: 304 }) : feed(fx("rss2.xml"), { etag: '"v1"' })(),
    });
    await runOnce({ db: db.asD1(), fetch: f, now: T0, cfg: CONFIG });
    expect((await runOnce({ db: db.asD1(), fetch: f, now: hours(1), cfg: CONFIG })).due).toBe(0);
    status = 304;
    const s = await runOnce({ db: db.asD1(), fetch: f, now: hours(7), cfg: CONFIG });
    expect(s).toMatchObject({ due: 1, not_modified: 1, new_items: 0 });
    expect(calls[1]!.headers["If-None-Match"]).toBe('"v1"');
    expect(state(db, "s_webkit")).toMatchObject({ last_http: 304, not_modified: 1, fetches: 2, etag: '"v1"' });
  });

  it("later fetches: only unseen items are new, with first_seen_at = now", async () => {
    addSource(db, "s_webkit", "https://webkit.org/feed/");
    let body = fx("rss2.xml");
    const { f } = fakeFetch({ "https://webkit.org/feed/": () => feed(body)() });
    await runOnce({ db: db.asD1(), fetch: f, now: T0, cfg: CONFIG });
    body = body.replace("<item>", `<item><title>Brand new</title><link>https://webkit.org/blog/10000/</link><pubDate>Fri, 04 Dec 2026 15:00:00 GMT</pubDate></item><item>`);
    const s = await runOnce({ db: db.asD1(), fetch: f, now: hours(7), cfg: CONFIG });
    expect(s.new_items).toBe(1);
    const n = items(db, "s_webkit").find((i) => i.title === "Brand new")!;
    expect(n).toMatchObject({ first_seen_at: "2026-12-04T19:00:00Z", baseline: 0, published: "2026-12-04T15:00:00Z" });
    expect(items(db, "s_webkit")).toHaveLength(3);
    expect(state(db, "s_webkit")).toMatchObject({ last_new: 1, last_entry_at: "2026-12-04T15:00:00Z" });
  });

  it("a source's first successful fetch is its baseline, even after failed attempts", async () => {
    addSource(db, "s_late", "https://late.example/feed");
    let up = false;
    const { f } = fakeFetch({
      "https://late.example/feed": () => up ? feed(fx("rss2.xml"))() : new Response("down", { status: 503 }),
    });
    await runOnce({ db: db.asD1(), fetch: f, now: T0, cfg: CONFIG });
    expect(state(db, "s_late")).toMatchObject({ errors: 1, last_ok_at: null });
    up = true;
    const s = await runOnce({ db: db.asD1(), fetch: f, now: hours(24), cfg: CONFIG });
    expect(s.failed).toBe(0);
    const it2 = items(db, "s_late");
    expect(it2).toHaveLength(2);
    // dated items keep their published time as first_seen_at, as on a first fetch, so they don't look new today
    expect(it2.every((i) => String(i.first_seen_at) < "2026-12-04T12:00:00Z")).toBe(true);
  });

  it("records failures and backs off; a later success resets the error count", async () => {
    addSource(db, "s_a", "https://a.example/feed");
    let mode: "500" | "html" | "ok" | "throw" = "500";
    const { f } = fakeFetch({
      "https://a.example/feed": () => {
        if (mode === "throw") throw new TypeError("connection reset");
        if (mode === "500") return new Response("oops", { status: 500 });
        if (mode === "html") return new Response(fx("page.html"), { status: 200, headers: { "content-type": "text/html" } });
        return feed(fx("rss2.xml"))();
      },
    });
    await runOnce({ db: db.asD1(), fetch: f, now: T0, cfg: CONFIG });
    expect(state(db, "s_a")).toMatchObject({ last_http: 500, errors: 1, last_error: "HTTP 500" });
    const next1 = String(state(db, "s_a").next_fetch_at);
    expect(next1 >= "2026-12-05T00:00:00Z").toBe(true); // 6 h x 2

    mode = "html";
    await runOnce({ db: db.asD1(), fetch: f, now: hours(48), cfg: CONFIG });
    expect(state(db, "s_a")).toMatchObject({ errors: 2, last_error: "not a feed (unparseable or HTML)" });

    mode = "throw";
    await runOnce({ db: db.asD1(), fetch: f, now: hours(200), cfg: CONFIG });
    expect(state(db, "s_a")).toMatchObject({ errors: 3, last_http: 0 });
    expect(String(state(db, "s_a").last_error)).toContain("connection reset");

    mode = "ok";
    await runOnce({ db: db.asD1(), fetch: f, now: hours(400), cfg: CONFIG });
    expect(state(db, "s_a")).toMatchObject({ errors: 0, last_http: 200, last_error: null });
  });

  it("follows redirects, then fetches the new location; a registry feed_url change starts over", async () => {
    addSource(db, "s_m", "http://old.example/rss");
    const { f, calls } = fakeFetch({
      "http://old.example/rss": () => {
        const r = feed(fx("rss2.xml"))();
        Object.defineProperty(r, "url", { value: "https://new.example/feed.xml" });
        return r;
      },
      "https://new.example/feed.xml": feed(fx("rss2.xml"), { etag: '"n"' }),
      "https://other.example/feed": feed(fx("atom.xml")),
    });
    await runOnce({ db: db.asD1(), fetch: f, now: T0, cfg: CONFIG });
    expect(state(db, "s_m")).toMatchObject({ final_url: "https://new.example/feed.xml", url: "http://old.example/rss" });
    await runOnce({ db: db.asD1(), fetch: f, now: hours(8), cfg: CONFIG });
    expect(calls[1]!.url).toBe("https://new.example/feed.xml");

    db.db.prepare("UPDATE sources SET feed_url = ? WHERE source_id = ?").run("https://other.example/feed", "s_m");
    const s = await runOnce({ db: db.asD1(), fetch: f, now: hours(9), cfg: CONFIG }); // due at once despite next_fetch_at
    expect(s.due).toBe(1);
    expect(calls[2]!.url).toBe("https://other.example/feed");
    expect(calls[2]!.headers["If-None-Match"]).toBeUndefined();
    expect(state(db, "s_m")).toMatchObject({ url: "https://other.example/feed", final_url: null, fetches: 1 });
  });

  it("honors Retry-After on 429", async () => {
    addSource(db, "s_r", "https://r.example/feed");
    const { f } = fakeFetch({ "https://r.example/feed": () => new Response("", { status: 429, headers: { "retry-after": "86400" } }) });
    await runOnce({ db: db.asD1(), fetch: f, now: T0, cfg: CONFIG });
    expect(String(state(db, "s_r").next_fetch_at) >= "2026-12-05T12:00:00Z").toBe(true);
  });

  it("refuses oversized bodies", async () => {
    addSource(db, "s_big", "https://big.example/feed");
    const { f } = fakeFetch({ "https://big.example/feed": () => new Response("x".repeat(200), { status: 200 }) });
    await runOnce({ db: db.asD1(), fetch: f, now: T0, cfg: { ...CONFIG, max_bytes: 100 } });
    expect(state(db, "s_big")).toMatchObject({ last_http: 0, errors: 1 });
    expect(String(state(db, "s_big").last_error)).toContain("over 100 bytes");
  });

  it("respects the batch size, never-fetched sources first", async () => {
    for (let i = 0; i < 5; i++) addSource(db, `s_${i}`, `https://f${i}.example/feed`);
    const routes = Object.fromEntries(Array.from({ length: 5 }, (_, i) => [`https://f${i}.example/feed`, feed(fx("rss2.xml"))]));
    const { f } = fakeFetch(routes);
    const cfg = { ...CONFIG, batch: 3 };
    expect((await runOnce({ db: db.asD1(), fetch: f, now: T0, cfg })).due).toBe(3);
    expect((await runOnce({ db: db.asD1(), fetch: f, now: hours(0.2), cfg })).due).toBe(2);
    expect((await runOnce({ db: db.asD1(), fetch: f, now: hours(0.4), cfg })).due).toBe(0);
  });

  it("reads every active feed and release before the digest run, ahead of a backlog of quiet feeds (0027)", async () => {
    const xml = feed(fx("rss2.xml"));
    const routes: Record<string, Route> = {};
    const add = (id: string, status: string) => {
      addSource(db, id, `https://${id}.example/feed`, { status, cadence_days: 30 });
      routes[`https://${id}.example/feed`] = xml;
    };
    for (let i = 0; i < 90; i++) add(`a${i}`, "active");
    for (let i = 0; i < 100; i++) add(`d${i}`, "dead");
    const repos = Array.from({ length: 38 }, (_, i) => `o/r${i}`);
    for (const r of repos) routes[`https://github.com/${r}/releases.atom`] = xml;
    const { f } = fakeFetch(routes);
    const run = (now: Date, batch = CONFIG.batch) =>
      runOnce({ db: db.asD1(), fetch: f, now, cfg: { ...CONFIG, batch }, releases: repos });
    await run(new Date("2026-12-04T05:00:00Z"), 500); // Thursday 9 PM PT: everything once
    // and the dead feeds have been overdue for longer than the active ones
    db.db.prepare("UPDATE fetch_state SET next_fetch_at = '2026-12-04T15:00:00Z' WHERE source_id LIKE 'd%'").run();
    for (const m of ["00", "10", "20", "30"]) await run(new Date(`2026-12-04T16:${m}:00Z`)); // 8:00 to 8:30 PT
    const missed = db.rows("SELECT source_id FROM fetch_state WHERE source_id NOT LIKE 'd%' AND last_fetch_at < '2026-12-04T16:00:00Z'");
    expect(missed).toEqual([]);
  });

  it("prunes items past retention and does not bring them back", async () => {
    addSource(db, "s_webkit", "https://webkit.org/feed/");
    const { f } = fakeFetch({ "https://webkit.org/feed/": feed(fx("rss2.xml")) });
    await runOnce({ db: db.asD1(), fetch: f, now: T0, cfg: CONFIG });
    expect(items(db, "s_webkit")).toHaveLength(2);
    const later = hours(24 * 40);
    const s = await runOnce({ db: db.asD1(), fetch: f, now: later, cfg: CONFIG });
    expect(s.pruned).toBe(2);
    expect(s.new_items).toBe(0);
    expect(items(db, "s_webkit")).toHaveLength(0);
  });
});
