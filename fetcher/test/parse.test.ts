import { readFileSync } from "node:fs";
import { join } from "node:path";
import { describe, expect, it } from "vitest";
import { parseFeed } from "../src/channels/rss";
import { decode } from "../src/http";
import { clip, htmlToText, toIso } from "../src/text";

const fx = (n: string) => readFileSync(join(import.meta.dirname, "fixtures", n));
const text = (n: string) => fx(n).toString("utf8");

describe("parseFeed", () => {
  it("reads RSS 2.0: guid, author, snippet from description, relative links, RFC 822 dates", () => {
    const f = parseFeed(text("rss2.xml"), "https://webkit.org/feed/")!;
    expect(f.format).toBe("rss");
    expect(f.title).toBe("WebKit Blog");
    expect(f.siteUrl).toBe("https://webkit.org/"); // plain <link> wins over atom:link rel=self
    const [a, b, c] = f.items;
    expect(a).toEqual({
      guid: "https://webkit.org/?p=9999",
      url: "https://webkit.org/blog/9999/release-notes-for-stp-999/",
      title: "Release Notes for Safari Technology Preview 999",
      author: "Jon Davis",
      snippet: "Safari Technology Preview Release 999 is now available for download for macOS. It includes CSS & HTML fixes.",
      published: "2026-12-02T18:00:00Z",
    });
    expect(b!.title).toBe("WebKit Features in Safari 27.2 & more");
    expect(b!.url).toBe("https://webkit.org/blog/9998/webkit-features-in-safari-27-2/");
    expect(b!.guid).toBe(b!.url); // no guid: the link is the identity
    expect(b!.published).toBe("2026-12-01T01:00:00Z"); // PST
    expect(b!.snippet).toBe("Plain escaped text.");
    expect(c!.published).toBe("2019-01-01T00:00:00Z");
  });

  it("reads Atom: alternate link over replies, html titles, xhtml content, feed-level author", () => {
    const f = parseFeed(text("atom.xml"), "https://example.dev/atom.xml")!;
    expect(f.format).toBe("atom");
    expect(f.siteUrl).toBe("https://example.dev/");
    expect(f.items[0]).toEqual({
      guid: "tag:example.dev,2026:signals",
      url: "https://example.dev/posts/signals",
      title: "Signals in the platform",
      author: "Josh",
      snippet: "TC39 signals reach stage 2 .",
      published: "2026-12-03T17:00:00Z",
    });
    expect(f.items[1]!.published).toBeNull();
    expect(f.items[1]!.snippet).toBe("Short summary.");
  });

  it("reads RSS 1.0 (RDF) in its declared charset", () => {
    const body = decode(new Uint8Array(fx("rdf.xml")), "application/rdf+xml");
    const f = parseFeed(body, "https://lwn.example/rss")!;
    expect(f.format).toBe("rdf");
    expect(f.items).toHaveLength(1);
    expect(f.items[0]!.title).toBe("Café kernel news");
    expect(f.items[0]!.guid).toBe("https://lwn.example/Articles/1/");
    expect(f.items[0]!.published).toBe("2026-12-01T12:00:00Z");
  });

  it("reads JSON Feed, titling untitled posts from their text", () => {
    const f = parseFeed(text("feed.json"), "https://micro.example/feed.json")!;
    expect(f.format).toBe("json");
    expect(f.items.map((i) => [i.guid, i.title, i.author])).toEqual([
      ["1", "Bun 2.0", "Jarred"],
      ["2", "A post with no title but some text that becomes the title.", null],
    ]);
  });

  it("rejects HTML pages, garbage and empty bodies", () => {
    expect(parseFeed(text("page.html"), "https://x.example/")).toBeNull();
    expect(parseFeed("not xml", "https://x.example/")).toBeNull();
    expect(parseFeed("", "https://x.example/")).toBeNull();
    expect(parseFeed('{"items": []}', "https://x.example/")).toBeNull();
  });

  it("does not expand DOCTYPE entities", () => {
    const f = parseFeed(text("bomb.xml"), "https://bomb.example/feed");
    const t = f?.items[0]?.title ?? "";
    expect(t.length).toBeLessThan(50);
  });

  it("keeps snippets short and drops items with neither link nor title", () => {
    const long = "word ".repeat(200);
    const f = parseFeed(`<rss><channel><item><title>T</title><link>https://a.example/1</link><description>${long}</description></item><item><description>orphan</description></item></channel></rss>`, "https://a.example/feed", 50)!;
    expect(f.items).toHaveLength(1);
    expect(f.items[0]!.snippet!.length).toBeLessThanOrEqual(51);
  });
});

describe("text helpers", () => {
  it("htmlToText strips scripts, comments, tags and entities", () => {
    expect(htmlToText("<style>x{}</style><p>A&nbsp;&amp;&#x20AC;<!-- c --> <b>B</b></p>")).toBe("A &€ B");
  });
  it("clip cuts on a word boundary", () => {
    expect(clip("alpha beta gamma delta", 15)).toBe("alpha beta…");
  });
  it("toIso handles ISO, RFC 822, space-separated and junk", () => {
    expect(toIso("2026-12-01T10:00:00+02:00")).toBe("2026-12-01T08:00:00Z");
    expect(toIso("Tue, 01 Dec 2026 10:00:00 GMT")).toBe("2026-12-01T10:00:00Z");
    expect(toIso("2026-12-01 10:00:00Z")).toBe("2026-12-01T10:00:00Z");
    expect(toIso("yesterday")).toBeNull();
    expect(toIso("1970-01-01T00:00:00Z")).toBeNull();
  });
});
