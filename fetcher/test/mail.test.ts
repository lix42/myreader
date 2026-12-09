import { readFileSync } from "node:fs";
import { join } from "node:path";
import { beforeEach, describe, expect, it } from "vitest";
import { authResults, cleanHtml, failsAuth, listIdOf, parseIssue, webVersionUrl } from "../src/channels/email";
import { CONFIG } from "../src/config";
import { newsletterSourceId, r2Key, receive, type InboundMessage } from "../src/mail";
import { runOnce } from "../src/poll";
import { migratedDb, type D1Shim } from "./d1shim";

const eml = (n: string) => readFileSync(join(import.meta.dirname, "fixtures", "mail", n));
const NOW = new Date("2026-12-08T19:00:00Z");

function message(n: string, opts: { forwardFails?: boolean; size?: number } = {}) {
  const bytes = eml(n);
  const forwards: string[] = [];
  const msg: InboundMessage = {
    from: "bounce@example.com",
    to: "reader-test@n.example.dev",
    rawSize: opts.size ?? bytes.length,
    raw: new Response(bytes).body!,
    async forward(to) {
      if (opts.forwardFails) throw new Error("destination not verified");
      forwards.push(to);
    },
  };
  return { msg, forwards };
}

function fakeBucket() {
  const objects = new Map<string, string>();
  return { objects, put: async (k: string, v: unknown) => { objects.set(k, String(v)); return null as unknown as R2Object; } };
}

describe("email parsing", () => {
  it("reads sender, subject, date, web version and snippet; strips scripts and tracking pixels", async () => {
    const i = await parseIssue(eml("issue.eml"), CONFIG.email, 300, "2026-12-08T19:00:00Z");
    expect(i).toMatchObject({
      sender: "javascriptweekly.cooperpress.com",
      listId: "javascriptweekly.cooperpress.com",
      fromAddress: "jsw@peterc.org",
      senderName: "JavaScript Weekly",
      messageId: "<abc123@cooperpress.com>",
      subject: "JavaScript Weekly #760: Node 26 lands",
      published: "2026-12-03T16:30:00Z",
      webUrl: "https://javascriptweekly.com/link/1/web",
      confirm: false,
      auth: { spf: "pass", dkim: "pass", dmarc: "pass" },
    });
    expect(i.html).not.toContain("<script");
    expect(i.html).not.toContain("open.gif");
    expect(i.html).toContain("logo.png");
    expect(i.html).toContain("https://javascriptweekly.com/link/2/web"); // links stay for extract
    expect(i.snippet).toContain("Node 26 lands with a new permission model");
  });

  it("flags sign-up confirmations and falls back to the From address without a List-Id", async () => {
    const i = await parseIssue(eml("confirm.eml"), CONFIG.email, 300, "2026-12-08T19:00:00Z");
    expect(i).toMatchObject({ sender: "pragmaticengineer@substack.com", listId: null, confirm: true, webUrl: null });
    expect(i.html).toBe('<pre>Click to confirm: <a href="https://substack.com/confirm?token=secret">https://substack.com/confirm?token=secret</a> &lt;b&gt;</pre>');
  });

  it("small helpers", () => {
    expect(listIdOf("Pragmatic <PragmaticEngineer.substack.com>")).toBe("pragmaticengineer.substack.com");
    expect(listIdOf("bare.list.example")).toBe("bare.list.example");
    expect(listIdOf(null)).toBeNull();
    expect(authResults(["mx; spf=softfail smtp.mailfrom=x; dkim=pass"])).toEqual({ spf: "softfail", dkim: "pass", dmarc: null });
    expect(failsAuth({ spf: "fail", dkim: "pass", dmarc: null })).toBe(false);
    expect(failsAuth({ spf: "softfail", dkim: "none", dmarc: null })).toBe(true);
    expect(failsAuth({ spf: null, dkim: null, dmarc: null })).toBe(false); // nothing recorded: don't guess
    expect(cleanHtml('<img src="a" style="display:none"><img src="b" height=0><img src="c">')).toBe('<img src="c">');
    expect(webVersionUrl('<a href="mailto:x">view online</a><a href=\'https://w.example/1?a=1&amp;b=2\'>View <b>online</b></a>', ["view online"]))
      .toBe("https://w.example/1?a=1&b=2");
  });
});

describe("receive", () => {
  let db: D1Shim;
  beforeEach(() => {
    db = migratedDb();
  });

  it("forwards, stores the HTML in R2 and one newsletter item, and records the sender", async () => {
    const bucket = fakeBucket();
    const { msg, forwards } = message("issue.eml");
    const out = await receive(msg, { db: db.asD1(), bucket, now: NOW, cfg: CONFIG, forwardTo: "li@feedbin.example" });
    expect(forwards).toEqual(["li@feedbin.example"]);
    const sid = await newsletterSourceId("javascriptweekly.cooperpress.com");
    expect(out).toMatchObject({ result: "stored", source_id: sid, forwarded: true, confirm: false });

    const [item] = db.rows("SELECT * FROM fetched_items");
    expect(item).toMatchObject({ source_id: sid, kind: "newsletter", title: "JavaScript Weekly #760: Node 26 lands", baseline: 0,
      url: "https://javascriptweekly.com/link/1/web", first_seen_at: "2026-12-08T19:00:00Z", published: "2026-12-03T16:30:00Z" });
    expect([...bucket.objects.keys()]).toEqual([r2Key("mail/", "2026-12-08T19:00:00Z", String(item!.item_id))]);

    const [st] = db.rows("SELECT * FROM fetch_state");
    expect(st).toMatchObject({ kind: "newsletter", url: "mailto:javascriptweekly.cooperpress.com", fetches: 1, errors: 0 });
    expect(JSON.parse(String(st!.meta))).toMatchObject({ sender: "javascriptweekly.cooperpress.com", from: "jsw@peterc.org", name: "JavaScript Weekly" });

    // the same message again (a resend, or a retry) is not stored twice
    const again = await receive(message("issue.eml").msg, { db: db.asD1(), bucket, now: NOW, cfg: CONFIG });
    expect(again).toMatchObject({ result: "duplicate", forwarded: false });
    expect(db.rows("SELECT * FROM fetched_items")).toHaveLength(1);
  });

  it("records a sign-up confirmation on the sender, so Li can confirm it", async () => {
    const out = await receive(message("confirm.eml").msg, { db: db.asD1(), bucket: fakeBucket(), now: NOW, cfg: CONFIG });
    expect(out).toMatchObject({ result: "stored", confirm: true });
    const [st] = db.rows("SELECT meta FROM fetch_state");
    expect(JSON.parse(String(st!.meta)).confirm).toMatchObject({ subject: "Confirm your subscription to The Pragmatic Engineer" });
  });

  it("drops forged and oversized mail but still forwards it during the pilot; a failed forward doesn't stop storing", async () => {
    const forged = message("forged.eml");
    expect(await receive(forged.msg, { db: db.asD1(), bucket: fakeBucket(), now: NOW, cfg: CONFIG, forwardTo: "li@feedbin.example" }))
      .toMatchObject({ result: "dropped", forwarded: true });
    expect(await receive(message("issue.eml", { size: 9e6 }).msg, { db: db.asD1(), bucket: fakeBucket(), now: NOW, cfg: CONFIG }))
      .toMatchObject({ result: "dropped", reason: "over 5000000 bytes" });
    expect(db.rows("SELECT * FROM fetched_items")).toHaveLength(0);

    const out = await receive(message("issue.eml", { forwardFails: true }).msg,
      { db: db.asD1(), bucket: fakeBucket(), now: NOW, cfg: CONFIG, forwardTo: "li@feedbin.example" });
    expect(out).toMatchObject({ result: "stored", forwarded: false });
  });

  it("the RSS cron never picks up newsletter senders", async () => {
    await receive(message("issue.eml").msg, { db: db.asD1(), bucket: fakeBucket(), now: NOW, cfg: CONFIG });
    const s = await runOnce({ db: db.asD1(), fetch: async () => { throw new Error("no fetch expected"); }, now: NOW, cfg: CONFIG });
    expect(s.due).toBe(0);
  });
});
