/** Headlines (title, link and time only) from the feeds these news sites publish for readers. */
export type Feed = { r: "pk" | "w"; s: string; u: string };
export type Headline = { r: "pk" | "w"; s: string; t: string; u: string; at: number };
export type News = { at: number; news: Headline[]; missing: string[] };

const FEEDS: Feed[] = [
  { r: "pk", s: "Dawn", u: "https://www.dawn.com/feeds/business" },
  { r: "pk", s: "Business Recorder", u: "https://www.brecorder.com/feeds/markets" },
  { r: "pk", s: "Express Tribune", u: "https://tribune.com.pk/feed/business" },
  { r: "w", s: "BBC", u: "https://feeds.bbci.co.uk/news/business/rss.xml" },
];
const MINUTE = 60_000;
const HOUR = 60 * MINUTE;
const OLDEST = 72 * HOUR;
const LARGEST = 3_000_000;
const NAMES: Record<string, string> = { amp: "&", lt: "<", gt: ">", quot: '"', apos: "'", nbsp: " " };

function plain(value: string): string {
  const cdata = /^\s*<!\[CDATA\[([\s\S]*?)\]\]>\s*$/.exec(value);
  return (cdata?.[1] ?? value)
    .replace(/&(#x[\da-f]{1,6}|#\d{1,7}|\w{2,6});/gi, (all, code: string) => {
      if (code[0] !== "#") return NAMES[code.toLowerCase()] ?? all;
      const n = /^#x/i.test(code) ? parseInt(code.slice(2), 16) : Number(code.slice(1));
      return n > 0 && n <= 0x10ffff ? String.fromCodePoint(n) : "";
    })
    .replace(/\s+/g, " ")
    .trim();
}

export function readFeed(xml: string, feed: Feed, now: number): Headline[] {
  if (!/<(rss|rdf:RDF)[\s>]/i.test(xml)) throw new Error("not a feed");
  const found: Headline[] = [];
  for (const piece of xml.split(/<item[\s>]/i).slice(1)) {
    const field = (name: string) => plain(new RegExp(`<${name}(?:\\s[^>]*)?>([\\s\\S]*?)</${name}>`, "i").exec(piece)?.[1] ?? "");
    const t = field("title").slice(0, 300);
    const u = field("link");
    const at = Math.min(Date.parse(field("pubDate")), now);
    if (t && /^https:\/\/\S+$/.test(u) && now - at < OLDEST) found.push({ r: feed.r, s: feed.s, t, u, at });
  }
  return found;
}

async function download(address: string): Promise<string> {
  const reply = await fetch(address, { signal: AbortSignal.timeout(12_000), cache: "no-store" });
  if (!reply.ok) throw new Error(`answer ${reply.status}`);
  const xml = await reply.text();
  if (xml.length > LARGEST) throw new Error("too large");
  return xml;
}

/** Asks the sites at most once an hour. People who look at the same time share one visit. */
export function collector(feeds = FEEDS, get = download, clock = Date.now) {
  const last = new Map<string, Headline[]>();
  let at = 0;
  let next = 0;
  let missing: string[] = [];
  let visit: Promise<void> | null = null;

  async function collect() {
    const now = clock();
    const failed: string[] = [];
    await Promise.all(
      feeds.map(async (feed) => {
        try {
          last.set(feed.s, readFeed(await get(feed.u), feed, now));
        } catch {
          failed.push(feed.s);
        }
      }),
    );
    missing = failed;
    if (failed.length < feeds.length) at = now;
    next = now + (failed.length ? 5 * MINUTE : HOUR);
  }

  return async (): Promise<News> => {
    if (clock() >= next) await (visit ??= collect().finally(() => (visit = null)));
    const once = new Map<string, Headline>();
    for (const n of [...last.values()].flat()) if (clock() - n.at < OLDEST) once.set(n.u, n);
    const newest = [...once.values()].sort((a, b) => b.at - a.at);
    const count = { pk: 0, w: 0 };
    return { at, missing, news: newest.filter((n) => ++count[n.r] <= 12) };
  };
}

export const latestNews = collector();
