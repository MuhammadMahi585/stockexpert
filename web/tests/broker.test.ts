import { describe, expect, test } from "vitest";
import { type Item, holdings, readFile } from "../lib/broker";
import { readMails } from "../lib/mailbox";

/** One line of a page: words at their places. */
const line = (y: number, ...cells: [number, string][]): Item[] =>
  cells.map(([x, str]) => ({ x, y, str }));
const trade = (y: number, sym: string, q: string, net: string, amount: string) =>
  line(y, [4, "0245038" + (y % 10)], [47, "Ready"], [80, "14-10-26"], [119, sym], [201, q], [237, "9"], [282, "0.1"],
    [341, "0.1"], [383, net], [440, "0.1"], [489, "0.1"], [545, amount]);
const day = (date: string, total: string, ...rows: Item[][]) => [
  [...line(560, [4, "Trade Date"], [57, date]), ...rows.flat(), ...line(168.4, [2, "Grand Total :"]), ...line(170.5, [197, total], [541, "1"])],
];
const buy = day("13/10/2026", "110", trade(493, "AAA", "100", "10.0", "1,000.00"), trade(454, "BBB", "10", "50.0", "500.00"));
const statement = [
  [
    ...line(746, [215, "JS GLOBAL CAPITAL LIMITED"]), ...line(499, [250, "As On 30-09-2026"]),
    ...line(482, [7, "Item Symbol"], [67, "Item Name"]),
    ...line(465, [7, "CCC"], [67, "C 100 LIMITED"], [320, "1,020"], [443, "1,020"], [505, "1,020"], [571, "0"]),
    ...line(425, [237, "Total :"], [320, "1,020"], [443, "1,020"]),
  ],
];

describe("a trade confirmation", () => {
  test("gives buys, and sales as less than nothing", () => {
    const sale = day("14/10/2026", "-40", trade(493, "AAA", "40", "12.0", "-480.00"));
    expect(readFile(buy)).toEqual({ kind: "trades", date: "2026-10-13", rows: [["AAA", 100, 1000], ["BBB", 10, 500]] });
    expect(readFile(sale)).toEqual({ kind: "trades", date: "2026-10-14", rows: [["AAA", -40, 480]] });
  });
  test("is refused when it does not add up or looks different", () => {
    expect(() => readFile(day("13/10/2026", "99", trade(493, "AAA", "100", "10", "1,000.00")))).toThrow();
    expect(() => readFile(day("13/10/2026", "100", trade(493, "AAA", "100", "10", "1,000.00").slice(0, 9)))).toThrow();
    expect(() => readFile([line(500, [4, "Hello"])])).toThrow();
  });
});

test("a statement without a list of shares changes nothing", () => {
  expect(readFile([line(746, [215, "Statement Of Account"])])).toMatchObject({ kind: "trades", rows: [] });
});

test("a statement gives what was owned that day", () => {
  expect(readFile(statement)).toEqual({ kind: "owned", date: "2026-09-30", rows: [["CCC", 1020]] });
});

describe("what is owned now", () => {
  const t = (date: string, ...rows: [string, number, number][]) => ({ kind: "trades" as const, date, rows });
  test("the average price stays the same after a sale and starts again after selling all", () => {
    const list = holdings([t("2026-10-03", ["AAA", -50, 900]), t("2026-10-01", ["AAA", 100, 1000]), t("2026-10-02", ["AAA", 100, 2000])]);
    expect(list.own).toEqual([{ sym: "AAA", q: 150, avg: 15, since: "2026-10-01" }]);
    const again = holdings([t("2026-10-01", ["AAA", 10, 100]), t("2026-10-02", ["AAA", -10, 90]), t("2026-10-05", ["AAA", 5, 100])]);
    expect(again.own).toEqual([{ sym: "AAA", q: 5, avg: 20, since: "2026-10-05" }]);
  });
  test("the statement corrects the count, and older trades are not counted twice", () => {
    const list = holdings([
      t("2026-09-01", ["AAA", 10, 100], ["OLD", 7, 70]),
      { kind: "owned", date: "2026-09-30", rows: [["AAA", 12], ["CCC", 5]] },
      t("2026-10-02", ["AAA", -2, 30]),
    ]);
    expect(list.own).toEqual([
      { sym: "AAA", q: 10, avg: 10, since: "2026-09-01" },
      { sym: "CCC", q: 5, avg: 0, since: "2026-09-30" },
    ]);
  });
  test("shares sold are named, so they can leave the page, and selling too many is reported", () => {
    const list = holdings([t("2026-10-01", ["AAA", 5, 50]), t("2026-10-02", ["AAA", -9, 90])]);
    expect(list).toMatchObject({ own: [], seen: ["AAA"], odd: ["AAA"] });
  });
});

describe("reading the mailbox", () => {
  const box = (files: Record<number, string>, log: string[] = []) => ({
    list: async () => Object.keys(files).map(Number),
    pdf: async (id: number) => { log.push(`get ${id}`); return files[id]!; },
  });
  const read = async (file: string) => {
    if (file === "bad") throw new Error("unknown layout");
    return { kind: "trades" as const, date: file, rows: [["AAA", 1, 10] as [string, number, number]] };
  };
  test("each email is read once", async () => {
    const log: string[] = [], known = {};
    await readMails(box({ 1: "2026-10-01", 2: "2026-10-02" }, log), known, read);
    const second = await readMails(box({ 1: "2026-10-01", 2: "2026-10-02", 3: "2026-10-03" }, log), known, read);
    expect(log).toEqual(["get 1", "get 2", "get 3"]);
    expect(second.files).toHaveLength(3);
  });
  test("nothing is given when the mailbox stops answering", async () => {
    const broken = { list: async () => [1], pdf: async () => { throw new Error("offline"); } };
    await expect(readMails(broken, {}, read)).rejects.toThrow("offline");
  });
  test("an email that cannot be read is reported, not guessed", async () => {
    const r = await readMails(box({ 1: "2026-10-01", 2: "bad" }), {}, read);
    expect(r).toMatchObject({ unread: 1 });
    expect(r.files).toHaveLength(1);
  });
});
