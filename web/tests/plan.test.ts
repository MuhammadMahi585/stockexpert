import { readFileSync } from "node:fs";
import { join } from "node:path";
import { runInNewContext } from "node:vm";
import { expect, test } from "vitest";

const box: any = {};
runInNewContext(readFileSync(join(import.meta.dirname, "../../design/plan.js"), "utf8"), box);
const { choose, share, outlook, summary, catchUp } = box;

const wave = (sd: number, k: number) => {
  const h = [100];
  for (let i = 1; i < 247; i++) h.push(h[i - 1]! * (1 + sd * Math.sin(i * k) * 1.4));
  return h;
};
const row = (sym: string, over: object = {}) => ({
  sym, name: sym, sec: `S-${sym}`, price: 100, sd: 0.02, risk: "Low", above: 0.1, traded: 5e7, sha: "yes",
  h1: { score: 80 }, h12: { score: 80 }, hist: wave(0.02, sym.charCodeAt(0)), ...over,
});
const base = { budget: 60_000, sharia: true, owned: [], divs: {} };

test("leaves out high risk, falling, unranked, hardly traded and non-Shariah shares", () => {
  const rows = [
    row("A"), row("B", { risk: "High" }), row("C", { above: -0.01 }), row("D", { h1: undefined }),
    row("E", { traded: 1e5 }), row("F", { sha: "no" }), row("G", { sha: "unk" }), row("H"),
  ];
  expect(choose({ ...base, rows }).map((x: any) => x.s.sym)).toEqual(["A", "H"]);
  expect(choose({ ...base, sharia: false, rows }).map((x: any) => x.s.sym)).toEqual(["A", "F", "G", "H"]);
});

test("a good dividend lifts a share above an equal one", () => {
  const picks = choose({ ...base, rows: [row("A"), row("B")], divs: { B: { yield: 0.1 } } });
  expect(picks[0].s.sym).toBe("B");
});

test("takes at most 5 shares and 2 from one sector", () => {
  const rows = "ABCDEFGH".split("").map((s, i) => row(s, { sec: i < 4 ? "Banks" : `S${i}`, h1: { score: 99 - i } }));
  expect(choose({ ...base, rows }).map((x: any) => x.s.sym)).toEqual(["A", "B", "E", "F", "G"]);
});

test("does not add to a share or a sector that is already large in the portfolio", () => {
  const rows = [row("A"), row("B", { sec: "Oil" }), row("C")];
  const owned = [{ s: row("A"), q: 500 }, { s: row("Z", { sec: "Oil" }), q: 800 }];
  expect(choose({ ...base, rows, owned }).map((x: any) => x.s.sym)).toEqual(["C"]);
});

test("a share too expensive for the budget is not chosen", () => {
  expect(choose({ ...base, budget: 3000, rows: [row("A", { price: 5000 }), row("B")] }).map((x: any) => x.s.sym)).toEqual(["B"]);
});

test("spends whole shares only and never more than each month allows", () => {
  const rows = [row("A", { price: 672.22 }), row("B", { price: 72.29 }), row("C", { price: 1260.67, sd: 0.03 })];
  const buys = share(choose({ ...base, budget: 30_000, rows }), 30_000);
  let left = 0;
  for (let m = 0; m < 3; m++) {
    const spent = buys.reduce((a: number, b: any) => a + b.q[m] * b.s.price * 1.005, 0);
    left += 10_000 - spent;
    expect(left).toBeGreaterThanOrEqual(-1e-6);
  }
  expect(buys.every((b: any) => b.q.every((n: number) => Number.isInteger(n) && n >= 0))).toBe(true);
  expect(left).toBeLessThan(2500);
});

test("puts less money in the shares that move more", () => {
  const buys = share(choose({ ...base, rows: [row("A"), row("B", { sd: 0.04 })] }), 60_000);
  const money = (s: string) => buys.find((b: any) => b.s.sym === s).q.reduce((a: number, n: number) => a + n, 0);
  expect(money("A")).toBeGreaterThan(money("B") * 1.5);
});

test("buying more of an owned share stops at a quarter of the whole portfolio", () => {
  const owned = [{ s: row("A"), q: 200 }];
  const buys = share(choose({ ...base, rows: [row("A")], owned }), 60_000); // 25% of 80,000 is reached already
  expect(buys).toEqual([]);
  const more = share(choose({ ...base, rows: [row("A")], owned: [{ s: row("A"), q: 100 }] }), 60_000);
  expect(more[0].q.reduce((a: number, n: number) => a + n, 0)).toBe(75);
});

test("no budget and no candidates give an empty plan", () => {
  expect(share(choose({ ...base, budget: 0, rows: [row("A")] }), 0)).toEqual([]);
  expect(share([], 5000)).toEqual([]);
});

test("the outlook adds up: money in, costs, dividends, and a range around it", () => {
  const A = row("A"), B = row("B");
  const buys = [{ s: B, q: [10, 10, 10] }];
  const o = outlook({ owned: [{ s: A, q: 50, avg: 120 }], buys, budget: 4000, months: [1, 2, 3], divs: { B: { paid: 8, payments: 4, months: [2, 5, 8, 11] } } });
  expect(o.now).toBe(5000);
  expect(o.soFar).toBe(-1000);
  expect(o.spent).toBe(3000);
  expect(o.costs).toBeCloseTo(15);
  expect(o.cash).toBeCloseTo(985);
  expect(o.dividends).toBeCloseTo(40); // 20 shares are owned when February pays Rs 2
  expect(o.middle).toBeCloseTo(9000 - 15 + 40);
  expect(o.low).toBeLessThan(o.middle);
  expect(o.high).toBeGreaterThan(o.middle);
  expect(o.loss).toBeGreaterThan(0.2);
  expect(o.loss).toBeLessThan(0.8);
});

test("the outlook is the same each time and does not promise a rise from past gains", () => {
  const up = row("U", { hist: Array.from({ length: 247 }, (_, i) => 100 * 1.004 ** i * (1 + 0.02 * Math.sin(i * 2))) });
  const ask = () => outlook({ owned: [{ s: up, q: 100, avg: 100 }], buys: [], budget: 0, months: [1, 2, 3], divs: {} });
  expect(ask()).toEqual(ask());
  expect(ask().middle).toBe(10_000);
  expect((ask().low + ask().high) / 2).toBeGreaterThan(9_300);
  expect((ask().low + ask().high) / 2).toBeLessThan(10_700);
});

test("adds up the portfolio and finds its best, weakest and largest shares", () => {
  const owned = [
    { q: 10, avg: 80, s: row("A", { price: 100, sec: "Oil", hist: [90, 95], newer: [["2026-12-29", 100]] }) },
    { q: 5, avg: 250, s: row("B", { price: 200, sec: "Oil", hist: [210, 200] }) },
    { q: 1, avg: 500, s: row("C", { price: 500, sec: "Bank", hist: [500] }) },
  ];
  const x = summary(owned, { A: { paid: 4 } });
  expect([x.value, x.cost, x.gain, x.dividends]).toEqual([2500, 2550, -50, 40]);
  expect(x.gain / x.cost).toBeCloseTo(x.change);
  expect(x.day).toBeCloseTo(10 * 5 + 5 * -10); // A from 95 to 100, B from 210 to 200
  expect([x.best.s.sym, x.worst.s.sym, x.top.s.sym]).toEqual(["A", "B", "A"]);
  expect([x.top.part, x.sector.name, x.sector.part]).toEqual([0.4, "Oil", 0.8]);
});

test("an empty portfolio has no totals, and free shares do not divide by zero", () => {
  expect(summary([], {})).toBeNull();
  expect(summary([{ q: 1, avg: 0, s: row("A") }], {}).change).toBeNull();
});

test("typed shares follow the new days: days held and highest price", () => {
  const s = row("A", { on: "2026-12-29", hist: [100, 101, 120], newer: [["2026-12-29", 130]] });
  const dates = ["2026-12-22", "2026-12-23", "2026-12-24"];
  const o = { sym: "A", q: 1, avg: 90, hi: 105, d: 4, p: "short" };
  expect(catchUp({ ...o, on: "2026-12-23" }, s, dates)).toEqual({ ...o, hi: 130, d: 6, on: "2026-12-29" });
  expect(catchUp({ ...o, on: "2026-12-29" }, s, dates)).toEqual({ ...o, on: "2026-12-29" });
  expect(catchUp(o, s, dates)).toEqual({ ...o, on: "2026-12-29" }); // saved before this was recorded
});
