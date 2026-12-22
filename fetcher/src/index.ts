// myreader fetcher (docs/decisions/0012): a Cloudflare Worker that polls the RSS sources in the D1 registry and the
// watchlist repos' releases (0022) on a cron and stores what it finds in fetch_state / fetched_items. It also receives
// email newsletters (0016). Social feeds and pages without RSS follow, in that order, as more channels under src/channels/.
import { CONFIG, RELEASE_REPOS } from "./config";
import { receive } from "./mail";
import { runOnce } from "./poll";

export interface Env {
  DB: D1Database;
  MAIL: R2Bucket;
  /** Secret: Li's Feedbin newsletter address, forwarded to during the email pilot (0016). Unset: no forwarding. */
  FEEDBIN_FORWARD_TO?: string;
}

export default {
  async scheduled(controller, env) {
    const summary = await runOnce({ db: env.DB, fetch: (u, i) => fetch(u, i), now: new Date(controller.scheduledTime), cfg: CONFIG,
      releases: RELEASE_REPOS });
    console.log(JSON.stringify({ event: "fetch_run", ...summary }));
  },
  // Email newsletters (0016): Email Routing hands each message for the newsletter address on n.xuli.dev to this.
  async email(message, env) {
    const out = await receive(message, { db: env.DB, bucket: env.MAIL, now: new Date(), cfg: CONFIG, forwardTo: env.FEEDBIN_FORWARD_TO });
    console.log(JSON.stringify(out));
  },
  // No HTTP surface in v1: the data is read from D1 (selffetch.py). Answer 404 to anything else.
  async fetch() {
    return new Response("Not found", { status: 404 });
  },
} satisfies ExportedHandler<Env>;
