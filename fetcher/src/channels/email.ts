// Email newsletters (docs/decisions/0016): one received message -> one issue. Pure, so it is testable on fixture
// emails. The receiver (../mail.ts) stores the cleaned HTML in R2 and the issue in fetched_items; pipeline.py
// extracts the links later, as it does for Feedbin newsletters. Nothing here follows a link.
import PostalMime, { type Address, type Email } from "postal-mime";
import { clip, decodeEntities, htmlToText, toIso } from "../text";

export interface EmailConfig {
  confirm_subject: string[];
  web_version_text: string[];
}

export interface ParsedIssue {
  /** Who sent it: the List-Id when there is one, else the From address. Lowercase. Identifies the newsletter. */
  sender: string;
  senderName: string | null;
  listId: string | null;
  fromAddress: string | null;
  messageId: string;
  subject: string | null;
  published: string | null;
  /** The issue's "view in browser" page, when the email links one. */
  webUrl: string | null;
  snippet: string | null;
  /** The body to keep: HTML with scripts and tracking pixels removed, or the text part in <pre>. */
  html: string;
  /** Looks like a sign-up confirmation: Li clicks it, never the code. */
  confirm: boolean;
  /** SPF and DKIM as Cloudflare recorded them, e.g. { spf: "pass", dkim: "fail" }. */
  auth: { spf: string | null; dkim: string | null; dmarc: string | null };
}

const first = (a: Address | Address[] | undefined): { name: string; address: string } | null => {
  const x = Array.isArray(a) ? a[0] : a;
  if (!x) return null;
  if (x.address) return { name: x.name, address: x.address };
  const m = x.group?.[0];
  return m ? { name: m.name, address: m.address } : null;
};

function header(email: Email, key: string): string | null {
  return email.headers.find((h) => h.key === key)?.value ?? null;
}

/** `List-Id: Pragmatic Engineer <pragmaticengineer.substack.com>` -> `pragmaticengineer.substack.com`. */
export function listIdOf(v: string | null): string | null {
  if (!v) return null;
  const m = v.match(/<([^<>\s]+)>/);
  const id = (m?.[1] ?? v).trim().toLowerCase();
  return id && /[a-z0-9]/.test(id) ? id : null;
}

/** The first result of each method in Authentication-Results headers (Cloudflare adds its own on receipt). */
export function authResults(values: string[]): { spf: string | null; dkim: string | null; dmarc: string | null } {
  const out: { spf: string | null; dkim: string | null; dmarc: string | null } = { spf: null, dkim: null, dmarc: null };
  for (const v of values) {
    for (const k of ["spf", "dkim", "dmarc"] as const) {
      if (out[k]) continue;
      const m = v.match(new RegExp(`\\b${k}=([a-z]+)`, "i"));
      if (m) out[k] = m[1]!.toLowerCase();
    }
  }
  return out;
}

/** Drop only when the sender is clearly forged: neither SPF nor DKIM passes, and at least one of them was checked. */
export function failsAuth(a: ParsedIssue["auth"]): boolean {
  if (a.spf === "pass" || a.dkim === "pass") return false;
  return a.spf != null || a.dkim != null;
}

/** Scripts, comments and 1x1 tracking images removed. Links stay as they are: extract decides what to do with them. */
export function cleanHtml(html: string): string {
  return html
    .replace(/<(script|noscript|iframe|object|embed)\b[\s\S]*?<\/\1\s*>/gi, "")
    .replace(/<(script|iframe|object|embed)\b[^>]*\/?>/gi, "")
    .replace(/<!--[\s\S]*?-->/g, "")
    .replace(/<img\b[^>]*>/gi, (tag) =>
      /\b(width|height)\s*=\s*["']?\s*[01](px)?\s*["'\s>\/]/i.test(tag) || /display\s*:\s*none/i.test(tag) ? "" : tag);
}

/** The href of the first link whose text reads like "view in browser". */
export function webVersionUrl(html: string, phrases: string[]): string | null {
  const re = /<a\b[^>]*\bhref\s*=\s*("([^"]*)"|'([^']*)')[^>]*>([\s\S]*?)<\/a\s*>/gi;
  for (const m of html.matchAll(re)) {
    const text = htmlToText(m[4] ?? "").toLowerCase();
    if (!text || !phrases.some((p) => text.includes(p))) continue;
    const href = decodeEntities((m[2] ?? m[3] ?? "").trim());
    if (/^https?:\/\//i.test(href)) return href;
  }
  return null;
}

export function looksLikeConfirmation(subject: string | null, phrases: string[]): boolean {
  const s = (subject ?? "").toLowerCase();
  return phrases.some((p) => s.includes(p));
}

const escapeHtml = (s: string) => s.replace(/[&<>"]/g, (c) => ({ "&": "&amp;", "<": "&lt;", ">": "&gt;", '"': "&quot;" })[c]!);

/** A text-only email as HTML extract can read: escaped, with bare URLs turned into links. */
export function textToHtml(text: string): string {
  const linked = escapeHtml(text.trim()).replace(/https?:\/\/[^\s<>"]+[^\s<>".,;:!?)\]]/g, (u) => `<a href="${u}">${u}</a>`);
  return `<pre>${linked}</pre>`;
}

export async function parseIssue(raw: string | ArrayBuffer | Uint8Array, cfg: EmailConfig, snippetChars: number,
  receivedAt: string): Promise<ParsedIssue> {
  const email = await PostalMime.parse(raw);
  const from = first(email.from);
  const listId = listIdOf(header(email, "list-id"));
  const fromAddress = from?.address?.toLowerCase() || null;
  const sender = listId ?? fromAddress ?? "unknown";
  const html = email.html ? cleanHtml(email.html) : textToHtml(email.text ?? "");
  const text = email.html ? htmlToText(html) : (email.text ?? "").replace(/\s+/g, " ").trim();
  const subject = email.subject?.trim() || null;
  const published = toIso(email.date) ?? receivedAt;
  return {
    sender,
    senderName: from?.name?.trim() || null,
    listId,
    fromAddress,
    // Without a Message-ID, sender + date + subject still names one issue.
    messageId: (email.messageId ?? "").trim() || `${sender}|${published}|${subject ?? ""}`,
    subject,
    published: published > receivedAt ? receivedAt : published, // a sender clock in the future is not a reason to rank it first
    webUrl: email.html ? webVersionUrl(email.html, cfg.web_version_text) : null,
    snippet: text ? clip(text, snippetChars) : null,
    html,
    confirm: looksLikeConfirmation(subject, cfg.confirm_subject),
    auth: authResults(email.headers.filter((h) => h.key === "authentication-results").map((h) => h.value)),
  };
}
