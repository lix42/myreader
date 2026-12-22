// Settings live in ../../signals.json under "fetcher" (config over code), bundled at build time.
import signals from "../../signals.json";
import watchlist from "../../watchlist.json";

export const CONFIG = signals.fetcher;
export type FetcherConfig = typeof CONFIG;
/** The GitHub releases watchlist (0013): polled here because the cloud run can't reach github.com (0022). */
export const RELEASE_REPOS: string[] = watchlist.repos.map((r) => r.repo);
export const USER_AGENT = "myreader-fetcher/0.1 (+personal feed reader; polls at most hourly)";
