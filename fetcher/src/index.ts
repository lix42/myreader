// myreader fetcher (docs/decisions/0012): a Cloudflare Worker that polls the RSS sources in the D1 registry on a
// cron and stores what it finds in fetch_state / fetched_items. v1 is RSS only; email newsletters, social feeds and
// pages without RSS follow, in that order, as more channels under src/channels/.
import { CONFIG } from "./config";
import { runOnce } from "./poll";

export interface Env {
  DB: D1Database;
}

export default {
  async scheduled(controller, env) {
    const summary = await runOnce({ db: env.DB, fetch: (u, i) => fetch(u, i), now: new Date(controller.scheduledTime), cfg: CONFIG });
    console.log(JSON.stringify({ event: "fetch_run", ...summary }));
  },
  // No HTTP surface in v1: the data is read from D1 (selffetch.py). Answer 404 to anything else.
  async fetch() {
    return new Response("Not found", { status: 404 });
  },
} satisfies ExportedHandler<Env>;
