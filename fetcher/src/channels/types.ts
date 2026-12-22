// The contract every channel module meets. v1 has one channel (rss); email newsletters, social feeds and pages
// without RSS come later, in that order (0012), each as a module that turns what it receives into FetchedItems.

export type Kind = "rss" | "newsletter" | "social" | "web" | "release";

/** One item a channel produced, before it gets an id or first-seen time. */
export interface ParsedItem {
  guid: string;
  url: string | null;
  title: string | null;
  author: string | null;
  snippet: string | null;
  published: string | null; // ISO UTC
}

export interface ParsedFeed {
  format: "rss" | "rdf" | "atom" | "json";
  title: string | null;
  siteUrl: string | null;
  items: ParsedItem[];
}
