# Coverage outside frontend: proposed sources (2026-12-04)

Decision: [0013](../decisions/0013-coverage-beyond-frontend.md). Nothing here is subscribed yet. To follow one, Li
says "follow <site>", and the `follow-source` skill checks the registry first, finds and validates the feed, and
subscribes it with the tier given here.

**How sure these are.** This list was made in a session whose network could not reach most of these hosts, and it
could not read the registry either. So:
- "ok" = the feed URL answered 200 with a feed content type from that session.
- "guess" = the URL is from memory and not checked. The skill's discovery fixes a wrong path.
- Some may already be followed (the registry has 499 subscriptions). The skill's lookup catches that, so a duplicate
  ask is harmless.

## AI (now 1–2 newsletters)

| Source | Site | Feed (guess unless ok) | Tier | Why |
| --- | --- | --- | --- | --- |
| OpenAI News | openai.com/news | openai.com/news/rss.xml | t2 | Model and API launches, primary source |
| Google DeepMind | deepmind.google/discover/blog | deepmind.google/blog/rss.xml | t2 | Gemini and research launches |
| Google AI (The Keyword) | blog.google/technology/ai | blog.google/technology/ai/rss/ | t3 | Product-side AI launches, noisy |
| Hugging Face blog | huggingface.co/blog | huggingface.co/blog/feed.xml | t2 | Open model releases, tooling |
| Simon Willison | simonwillison.net | simonwillison.net/atom/everything/ | t2 | Not official, but the fastest reliable read on LLM releases for engineers |
| Import AI | importai.substack.com | importai.substack.com/feed | t2 | Weekly, research and policy |
| Latent Space | latent.space | latent.space/feed | t2 | AI engineering, interviews |
| Anthropic | anthropic.com/news | no public feed found | – | Claude Blog is already t2; check whether anthropic.com/news has a feed before adding |

## Security (now: almost nothing; only via HN)

| Source | Site | Feed | Tier | Why |
| --- | --- | --- | --- | --- |
| Socket blog | socket.dev/blog | socket.dev/api/blog/feed.atom | t2 | npm supply-chain attacks, first to report most of them |
| GitHub Security Lab / advisories | github.blog/security | github.blog/tag/security/feed/ | t2 | Ecosystem advisories, npm policy |
| Google Project Zero | googleprojectzero.blogspot.com | /feeds/posts/default | t2 | Low volume, high impact |
| OpenSSF | openssf.org/blog | openssf.org/feed/ | t3 | Supply-chain standards (SLSA, Sigstore) |
| Krebs on Security | krebsonsecurity.com | krebsonsecurity.com/feed/ | t3 | Major incidents; keyword gate keeps it quiet |
| Chrome Releases | chromereleases.googleblog.com | /feeds/posts/default | t3 | In-the-wild exploit fixes; very noisy, keyword-gated only |
| Node.js blog | nodejs.org/en/blog | nodejs.org/en/feed/blog.xml (ok) | t1 | Security releases and majors |

## Infra and platforms

| Source | Site | Feed | Tier | Why |
| --- | --- | --- | --- | --- |
| GitHub Changelog | github.blog/changelog | github.blog/changelog/feed/ | t3 | Actions, Copilot, npm changes; high volume |
| Cloudflare blog | blog.cloudflare.com | blog.cloudflare.com/rss/ | t2 | Workers, outages, web protocol work |
| Vercel | vercel.com/blog | vercel.com/atom | t1 | Next.js and platform changes |
| AWS News Blog | aws.amazon.com/blogs/aws | /blogs/aws/feed/ | t3 | Launches; keyword gate needed |
| Kubernetes blog | kubernetes.io/blog | kubernetes.io/feed.xml | t3 | Releases and deprecations |
| Fly.io blog | fly.io/blog | fly.io/blog/feed.xml | t2 | Well-written infra posts |
| Deno blog | deno.com/blog | deno.com/feed | t1 | Runtime releases |
| Bun blog | bun.sh/blog | bun.sh/rss.xml | t1 | Runtime releases |

## Other thin areas

| Source | Site | Feed | Tier | Why |
| --- | --- | --- | --- | --- |
| Rust blog | blog.rust-lang.org | blog.rust-lang.org/feed.xml | t2 | Releases, governance |
| This Week in Rust | this-week-in-rust.org | this-week-in-rust.org/rss.xml | t2 | Second Rust newsletter for corroboration |
| Swift.org blog | swift.org/blog | swift.org/atom.xml (ok) | t2 | Swift releases |
| Apple Developer News | developer.apple.com/news | developer.apple.com/news/rss/news.rss (ok) | t2 | Platform and App Store policy |
| Android Developers Blog | android-developers.googleblog.com | /feeds/posts/default | t2 | Platform changes |
| Kotlin blog | blog.jetbrains.com/kotlin | blog.jetbrains.com/kotlin/feed/ | t3 | Kotlin and KMP releases |
| React Native blog | reactnative.dev/blog | reactnative.dev/blog/rss.xml | t1 | RN releases (repo also on the watchlist) |

Browser vendor blogs (WebKit, Mozilla Hacks, Chrome for Developers, TypeScript) are frontend and probably already
followed; `sources.py lookup` will say.

## Suggested order
Start with the ones that fill a hole with low noise: Socket, OpenAI, DeepMind, Hugging Face, Simon Willison,
Rust blog, This Week in Rust, Cloudflare. Then watch a week of digests before adding the t3 firehoses.
