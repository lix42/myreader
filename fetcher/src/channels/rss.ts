// RSS 2.0, RSS 1.0 (RDF), Atom and JSON Feed -> ParsedFeed. Mirrors sources.py parse_feed, plus guid, author and
// snippet, which the fetcher stores and sources.py doesn't need.
import { XMLParser } from "fast-xml-parser";
import { clip, htmlToText, toIso } from "../text";
import type { ParsedFeed, ParsedItem } from "./types";

const parser = new XMLParser({
  ignoreAttributes: false,
  attributeNamePrefix: "@_",
  removeNSPrefix: true, // dc:date -> date, content:encoded -> encoded, atom:link -> link, rdf:RDF -> RDF
  textNodeName: "#text",
  parseTagValue: false,
  parseAttributeValue: false,
  trimValues: true,
  processEntities: true,
  htmlEntities: true,
  isArray: (name) => ["item", "entry", "link", "author", "creator"].includes(name),
  // Bodies stay raw markup: Atom xhtml content would otherwise lose its text order. htmlToText reduces them.
  stopNodes: ["*.description", "*.summary", "*.content", "*.encoded"],
});

type Node = unknown;
type Obj = Record<string, Node>;
const isObj = (v: Node): v is Obj => typeof v === "object" && v !== null && !Array.isArray(v);

/** Text of a node: a string, an element's #text, or the first non-empty of an array. */
function txt(v: Node): string | null {
  if (v == null) return null;
  if (typeof v === "string") return v.trim() || null;
  if (typeof v === "number" || typeof v === "boolean") return String(v);
  if (Array.isArray(v)) {
    for (const x of v) {
      const t = txt(x);
      if (t) return t;
    }
    return null;
  }
  if (isObj(v)) return txt(v["#text"]) ?? (Object.keys(v).some((k) => !k.startsWith("@_")) ? flatten(v) || null : null);
  return null;
}

/** All text under a node (Atom type="xhtml" content arrives as nested elements). */
function flatten(v: Node): string {
  if (typeof v === "string") return v;
  if (Array.isArray(v)) return v.map(flatten).join(" ");
  if (isObj(v)) return Object.entries(v).filter(([k]) => !k.startsWith("@_")).map(([, x]) => flatten(x)).join(" ");
  return "";
}

function pick(o: Obj, ...names: string[]): Node {
  for (const n of names) if (o[n] != null && txt(o[n])) return o[n];
  return undefined;
}

function absolute(u: string | null, base: string | null): string | null {
  if (!u) return null;
  try {
    const r = new URL(u.trim(), base ?? undefined);
    return r.protocol === "http:" || r.protocol === "https:" ? r.href : null;
  } catch {
    return null;
  }
}

/** Atom-style <link href rel>: the alternate (or rel-less) one, else the first with an href. */
function atomLink(links: Node): string | null {
  const arr = Array.isArray(links) ? links : links == null ? [] : [links];
  const objs = arr.filter(isObj).filter((l) => typeof l["@_href"] === "string");
  const alt = objs.find((l) => (l["@_rel"] ?? "alternate") === "alternate") ?? objs[0];
  return (alt?.["@_href"] as string | undefined) ?? null;
}

/** RSS <link>: a plain-text one wins over an atom:link that removeNSPrefix also named "link". */
function rssLink(links: Node): string | null {
  const arr = Array.isArray(links) ? links : links == null ? [] : [links];
  for (const l of arr) if (typeof l === "string" && l.trim()) return l.trim();
  return atomLink(arr);
}

function authorOf(v: Node): string | null {
  if (v == null) return null;
  const first = Array.isArray(v) ? v[0] : v;
  if (isObj(first) && first["name"] != null) return txt(first["name"]);
  return txt(first);
}

function snippetOf(v: Node, max: number): string | null {
  const raw = txt(v);
  if (!raw) return null;
  const t = htmlToText(raw);
  return t ? clip(t, max) : null;
}

function item(fields: {
  guid: string | null; url: string | null; title: string | null; author: string | null; body: Node; date: Node;
}, max: number): ParsedItem | null {
  const title = fields.title ? htmlToText(fields.title) || null : null;
  const snippet = snippetOf(fields.body, max);
  const published = toIso(txt(fields.date));
  const guid = fields.guid || fields.url || (title ? `${title}|${published ?? ""}` : null);
  if (!guid || (!fields.url && !title)) return null;
  return {
    guid,
    url: fields.url,
    title: title ?? (snippet ? clip(snippet, 120) : null), // JSON Feed / microblog posts often have no title
    author: fields.author ? htmlToText(fields.author) || null : null,
    snippet,
    published,
  };
}

function parseJson(body: string, base: string, max: number): ParsedFeed | null {
  let j: Obj;
  try {
    j = JSON.parse(body);
  } catch {
    return null;
  }
  if (!isObj(j) || !String(j["version"] ?? "").includes("jsonfeed")) return null;
  const site = absolute(txt(j["home_page_url"]), base);
  const items = (Array.isArray(j["items"]) ? j["items"] : []).filter(isObj).map((i) => {
    const url = absolute(txt(i["url"]) ?? txt(i["external_url"]), site ?? base);
    return item({
      guid: txt(i["id"]), url, title: txt(i["title"]),
      author: authorOf(i["authors"]) ?? authorOf(i["author"]),
      body: i["summary"] ?? i["content_text"] ?? i["content_html"],
      date: i["date_published"] ?? i["date_modified"],
    }, max);
  });
  return { format: "json", title: txt(j["title"]), siteUrl: site, items: items.filter((x): x is ParsedItem => !!x) };
}

/**
 * Parse a feed body. `base` (the feed URL after redirects) resolves relative links.
 * Returns null when the body is not a feed (HTML page, error page, broken XML).
 */
export function parseFeed(body: string, base: string, snippetChars = 300): ParsedFeed | null {
  const head = body.trimStart();
  if (head.startsWith("{")) return parseJson(head, base, snippetChars);
  if (!head.startsWith("<")) return null;
  // Drop the DOCTYPE (and any internal entity declarations) before parsing: feeds never need it, and it is the
  // only way to an entity-expansion bomb.
  const xml = head.replace(/<!DOCTYPE[^[>]*(\[[\s\S]*?\])?\s*>/i, "");
  let doc: Obj;
  try {
    doc = parser.parse(xml) as Obj;
  } catch {
    return null;
  }
  if (!isObj(doc)) return null;

  const rss = doc["rss"] ?? doc["RDF"];
  if (isObj(rss)) {
    const ch = isObj(rss["channel"]) ? rss["channel"] : {};
    const site = absolute(rssLink(ch["link"]), base);
    const raw = (ch["item"] ?? rss["item"] ?? []) as Node[]; // RSS 1.0 puts items next to the channel
    const items = raw.filter(isObj).map((i) => {
      const g = i["guid"];
      const guid = txt(g);
      const permalink = isObj(g) ? g["@_isPermaLink"] !== "false" : true;
      const url = absolute(rssLink(i["link"]) ?? (permalink && guid && /^https?:\/\//.test(guid) ? guid : null), site ?? base)
        ?? absolute(txt(i["@_about"]), base);
      return item({
        guid: guid ?? txt(i["@_about"]), url, title: txt(i["title"]),
        author: authorOf(i["creator"]) ?? authorOf(i["author"]),
        body: pick(i, "description", "summary", "encoded"),
        date: pick(i, "pubDate", "date", "published", "updated", "issued"),
      }, snippetChars);
    });
    return { format: doc["rss"] ? "rss" : "rdf", title: txt(ch["title"]), siteUrl: site, items: items.filter((x): x is ParsedItem => !!x) };
  }

  const feed = doc["feed"];
  if (isObj(feed)) {
    const site = absolute(atomLink(feed["link"]), base);
    const items = ((feed["entry"] ?? []) as Node[]).filter(isObj).map((e) => {
      const url = absolute(atomLink(e["link"]), site ?? base);
      return item({
        guid: txt(e["id"]), url, title: txt(e["title"]),
        author: authorOf(e["author"]) ?? authorOf(feed["author"]),
        body: pick(e, "summary", "content"),
        date: pick(e, "published", "updated", "issued"),
      }, snippetChars);
    });
    return { format: "atom", title: txt(feed["title"]), siteUrl: site, items: items.filter((x): x is ParsedItem => !!x) };
  }
  return null;
}
