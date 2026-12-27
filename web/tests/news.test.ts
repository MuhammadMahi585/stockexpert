import { expect, test } from "vitest";
import { collector, readFeed } from "../lib/news";

const NOW = Date.parse("2026-12-27T12:00:00Z");
const item = (title: string, link: string, date = "Sun, 27 Dec 2026 11:00:00 GMT") =>
  `<item><title>${title}</title><link>${link}</link><pubDate>${date}</pubDate></item>`;
const feed = (...items: string[]) => `<rss><channel><title>Site</title>${items.join("")}</channel></rss>`;
const DAWN = { r: "pk", s: "Dawn", u: "https://a.test/feed" } as const;
const BBC = { r: "w", s: "BBC", u: "https://b.test/feed" } as const;

test("reads titles, links and times", () => {
  const xml = feed(item("<![CDATA[Banks & oil]]>", "https://a.test/1"), item("Rupee&#8217;s week &amp; more", " https://a.test/2?x=1&amp;y=2 "));
  expect(readFeed(xml, DAWN, NOW)).toEqual([
    { r: "pk", s: "Dawn", t: "Banks & oil", u: "https://a.test/1", at: NOW - 3600e3 },
    { r: "pk", s: "Dawn", t: "Rupee’s week & more", u: "https://a.test/2?x=1&y=2", at: NOW - 3600e3 },
  ]);
});

test("leaves out unsafe links, old news and news without a date", () => {
  const xml = feed(
    item("bad", "javascript:alert(1)"), item("plain", "http://a.test/1"),
    item("old", "https://a.test/3", "Tue, 22 Dec 2026 11:00:00 GMT"), item("none", "https://a.test/4", "soon"),
    item("", "https://a.test/5"),
  );
  expect(readFeed(xml, DAWN, NOW)).toEqual([]);
});

test("a time in the future counts as now", () => {
  expect(readFeed(feed(item("t", "https://a.test/1", "Sun, 27 Dec 2026 18:00:00 GMT")), DAWN, NOW)[0]!.at).toBe(NOW);
});

test("a page that is not a feed is a failure, not an empty list", () => {
  expect(() => readFeed("<html>Please wait</html>", DAWN, NOW)).toThrow();
});

/** A pretend internet and clock. */
function world() {
  const w = { now: NOW, calls: 0, down: new Set<string>(), n: 1 };
  const get = async (address: string) => {
    w.calls++;
    if (w.down.has(address)) throw new Error("down");
    return feed(item(`news ${w.n}`, `${address}/${w.n}`, new Date(w.now).toUTCString()));
  };
  return { w, latest: collector([DAWN, BBC], get, () => w.now) };
}

test("asks the news sites once an hour, however many people look", async () => {
  const { w, latest } = world();
  await Promise.all([latest(), latest(), latest()]);
  w.now += 59 * 60e3;
  await latest();
  expect(w.calls).toBe(2);
  w.now += 60e3;
  w.n = 2;
  const news = await latest();
  expect(w.calls).toBe(4);
  expect(news.at).toBe(w.now);
  expect(news.news.map((n) => n.t)).toEqual(["news 2", "news 2"]);
});

test("a site that fails keeps its last headlines and is tried again after 5 minutes", async () => {
  const { w, latest } = world();
  await latest();
  w.now += 3600e3;
  w.n = 2;
  w.down.add(DAWN.u);
  const news = await latest();
  expect(news.news.map((n) => `${n.s} ${n.t}`).sort()).toEqual(["BBC news 2", "Dawn news 1"]);
  expect(news.missing).toEqual(["Dawn"]);
  w.down.clear();
  w.now += 5 * 60e3;
  expect((await latest()).missing).toEqual([]);
});

test("when every site fails, the time stays at the last good collection", async () => {
  const { w, latest } = world();
  await latest();
  w.now += 3600e3;
  w.down.add(DAWN.u).add(BBC.u);
  const news = await latest();
  expect(news.at).toBe(NOW);
  expect(news.news).toHaveLength(2);
});

test("shows at most 12 from Pakistan and 12 from the world, newest first, each once", async () => {
  const many = (address: string) => feed(...Array.from({ length: 20 }, (_, i) => item(`n${i}`, `${address}/${i}`, new Date(NOW - i * 60e3).toUTCString())), item("n0", `${address}/0`));
  const { news } = await collector([DAWN, BBC], async (a) => many(a), () => NOW)();
  expect(news).toHaveLength(24);
  expect(new Set(news.map((n) => n.u)).size).toBe(24);
  expect(news.map((n) => n.at)).toEqual(news.map((n) => n.at).sort((a, b) => b - a));
});
