// Settings live in ../../signals.json under "fetcher" (config over code), bundled at build time.
import signals from "../../signals.json";

export const CONFIG = signals.fetcher;
export type FetcherConfig = typeof CONFIG;
export const USER_AGENT = "myreader-fetcher/0.1 (+personal feed reader; polls at most hourly)";
