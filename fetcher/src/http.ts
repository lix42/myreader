// Conditional GET with a timeout and a size cap. GET only, no cookies, no credentials.
import { USER_AGENT } from "./config";

export type FetchFn = (input: string, init?: RequestInit) => Promise<Response>;

export interface GetResult {
  status: number;            // HTTP status; 0 = network error, timeout or oversized body
  body: string | null;       // decoded text on 2xx
  etag: string | null;
  lastModified: string | null;
  finalUrl: string;          // after redirects
  retryAfterS: number | null;
  error: string | null;
}

const ACCEPT = "application/rss+xml, application/atom+xml, application/feed+json, application/xml;q=0.9, text/xml;q=0.9, */*;q=0.5";

export function parseRetryAfter(v: string | null, now: Date): number | null {
  if (!v) return null;
  if (/^\d+$/.test(v.trim())) return parseInt(v, 10);
  const t = Date.parse(v);
  return Number.isNaN(t) ? null : Math.max(0, Math.round((t - now.getTime()) / 1000));
}

/** Charset from the Content-Type header, else from the XML declaration, else utf-8. */
export function decode(bytes: Uint8Array, contentType: string | null): string {
  const head = new TextDecoder("latin1").decode(bytes.subarray(0, 200));
  const label = /charset=["']?([\w.:-]+)/i.exec(contentType ?? "")?.[1] ?? /<\?xml[^>]*encoding=["']([\w.:-]+)["']/i.exec(head)?.[1] ?? "utf-8";
  try {
    return new TextDecoder(label.toLowerCase()).decode(bytes);
  } catch {
    return new TextDecoder("utf-8").decode(bytes);
  }
}

async function readCapped(res: Response, maxBytes: number): Promise<Uint8Array | null> {
  const len = Number(res.headers.get("content-length") ?? "0");
  if (len > maxBytes) return null;
  if (!res.body) return new Uint8Array();
  const reader = res.body.getReader();
  const parts: Uint8Array[] = [];
  let total = 0;
  for (;;) {
    const { done, value } = await reader.read();
    if (done) break;
    total += value.byteLength;
    if (total > maxBytes) {
      await reader.cancel();
      return null;
    }
    parts.push(value);
  }
  const out = new Uint8Array(total);
  let off = 0;
  for (const p of parts) { out.set(p, off); off += p.byteLength; }
  return out;
}

export async function conditionalGet(
  url: string,
  validators: { etag: string | null; lastModified: string | null },
  opts: { fetch: FetchFn; timeoutMs: number; maxBytes: number; now: Date },
): Promise<GetResult> {
  const headers: Record<string, string> = { "User-Agent": USER_AGENT, Accept: ACCEPT };
  if (validators.etag) headers["If-None-Match"] = validators.etag;
  if (validators.lastModified) headers["If-Modified-Since"] = validators.lastModified;
  const base = { body: null, etag: validators.etag, lastModified: validators.lastModified, finalUrl: url, retryAfterS: null };
  let res: Response;
  try {
    res = await opts.fetch(url, { method: "GET", headers, redirect: "follow", signal: AbortSignal.timeout(opts.timeoutMs) });
  } catch (e) {
    const name = (e as Error)?.name;
    return { ...base, status: 0, error: name === "TimeoutError" || name === "AbortError" ? "timeout" : `network: ${String((e as Error)?.message ?? e).slice(0, 200)}` };
  }
  const finalUrl = res.url || url;
  const common = {
    etag: res.headers.get("etag") ?? validators.etag,
    lastModified: res.headers.get("last-modified") ?? validators.lastModified,
    finalUrl,
    retryAfterS: parseRetryAfter(res.headers.get("retry-after"), opts.now),
  };
  if (res.status === 304) return { ...common, status: 304, body: null, error: null };
  if (!res.ok) {
    await res.body?.cancel();
    return { ...common, status: res.status, body: null, error: `HTTP ${res.status}` };
  }
  const bytes = await readCapped(res, opts.maxBytes).catch(() => null);
  if (!bytes) return { ...common, status: 0, body: null, error: `body over ${opts.maxBytes} bytes or unreadable` };
  return { ...common, status: res.status, body: decode(bytes, res.headers.get("content-type")), error: null };
}
