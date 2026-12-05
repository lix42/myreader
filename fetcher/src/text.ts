// Small text helpers shared by the channel parsers. No DOM in Workers, so HTML is reduced with regexes: good enough
// for snippets and titles, never used to extract links.

const NAMED: Record<string, string> = {
  amp: "&", lt: "<", gt: ">", quot: '"', apos: "'", nbsp: " ", ndash: "–", mdash: "—", hellip: "…",
  lsquo: "‘", rsquo: "’", ldquo: "“", rdquo: "”", laquo: "«", raquo: "»", copy: "©", reg: "®", trade: "™",
  middot: "·", bull: "•", eacute: "é", egrave: "è", aacute: "á", oacute: "ó", uuml: "ü", ouml: "ö", auml: "ä",
};

export function decodeEntities(s: string): string {
  return s.replace(/&(#x[0-9a-f]+|#\d+|[a-z][a-z0-9]*);/gi, (m, e: string) => {
    if (e[0] === "#") {
      const n = e[1] === "x" || e[1] === "X" ? parseInt(e.slice(2), 16) : parseInt(e.slice(1), 10);
      return Number.isFinite(n) && n > 0 && n <= 0x10ffff ? String.fromCodePoint(n) : m;
    }
    return NAMED[e.toLowerCase()] ?? m;
  });
}

/** HTML (or text) -> one line of plain text. */
export function htmlToText(html: string): string {
  const stripped = html
    .replace(/<!\[CDATA\[([\s\S]*?)\]\]>/g, "$1")
    .replace(/<(script|style|noscript|template)\b[\s\S]*?<\/\1\s*>/gi, " ")
    .replace(/<!--[\s\S]*?-->/g, " ")
    .replace(/<[^>]+>/g, " ");
  // Entities can encode tags (`&lt;p&gt;` in double-escaped feeds): decode, then strip once more.
  return decodeEntities(stripped).replace(/<[^>]+>/g, " ").replace(/\s+/g, " ").trim();
}

/** Cut at max characters, on a word boundary when one is near, without splitting a surrogate pair. */
export function clip(s: string, max: number): string {
  if (s.length <= max) return s;
  let cut = s.slice(0, max);
  if (/[\uD800-\uDBFF]$/.test(cut)) cut = cut.slice(0, -1);
  const sp = cut.lastIndexOf(" ");
  return (sp > max * 0.6 ? cut.slice(0, sp) : cut).trimEnd() + "…";
}

/** RFC 822 / RFC 3339 / ISO date -> ISO UTC (seconds), or null. */
export function toIso(s: unknown): string | null {
  if (typeof s !== "string" && typeof s !== "number") return null;
  const raw = String(s).trim();
  if (!raw) return null;
  let t = Date.parse(raw);
  if (Number.isNaN(t)) {
    // Common feed sloppiness: "Mon, 1 Dec 2026 10:00:00 PST" works, but "2026-12-01 10:00:00" (no T) and
    // trailing zone names like "UT" or "Z" after RFC 822 sometimes don't.
    t = Date.parse(raw.replace(/^(\d{4}-\d{2}-\d{2}) /, "$1T").replace(/\s+UT$/, " GMT"));
  }
  if (Number.isNaN(t)) return null;
  const d = new Date(t);
  if (d.getUTCFullYear() < 1995) return null;
  return d.toISOString().replace(/\.\d{3}Z$/, "Z");
}

export async function sha1Hex(s: string): Promise<string> {
  const buf = await crypto.subtle.digest("SHA-1", new TextEncoder().encode(s));
  return [...new Uint8Array(buf)].map((b) => b.toString(16).padStart(2, "0")).join("");
}

export function isoNow(now: Date): string {
  return now.toISOString().replace(/\.\d{3}Z$/, "Z");
}

export function addHours(now: Date, h: number): Date {
  return new Date(now.getTime() + h * 3600_000);
}
