import { mkdtempSync, readFileSync, rmSync, writeFileSync } from "node:fs";
import { tmpdir } from "node:os";
import { join } from "node:path";
import { afterEach, beforeEach, expect, test, vi } from "vitest";
import { cleanPlan, cleanShares } from "../lib/checks";
import { mailMemory } from "../lib/mailbox";
import { priceStatus, repeat, sharePage, watch } from "../lib/prices";

let folder: string;
beforeEach(() => void (folder = mkdtempSync(join(tmpdir(), "prices-"))));
afterEach(() => {
  vi.useRealTimers();
  rmSync(folder, { recursive: true });
});

const file = () => join(folder, "preview.html");
/** Supabase that gives one row, and remembers what was saved. */
const kept: unknown[] = [];
const db = (data: unknown) => {
  const q = { select: () => q, eq: () => q, maybeSingle: async () => ({ data }), upsert: async (row: unknown) => (kept.push(row), {}) };
  return { from: () => q } as unknown as Parameters<typeof sharePage>[0];
};
const saved = () => JSON.parse(readFileSync(join(folder, "watch.json"), "utf8"));

test("remembers which shares people own, and forgets them after a month", async () => {
  await watch(["PRL", "MARI"], folder, Date.parse("2026-12-01"));
  await watch(["MARI", "../x"], folder, Date.parse("2027-01-05"));
  expect(saved()).toEqual({ MARI: "2027-01-05" });
});

test("several people at once are all remembered, also after a damaged file", async () => {
  writeFileSync(join(folder, "watch.json"), "{");
  await Promise.all(["A", "B", "C"].map((s) => watch([s], folder)));
  expect(Object.keys(saved()).sort()).toEqual(["A", "B", "C"]);
});

test("runs at the start and every half hour, never twice at once, and survives a failure", async () => {
  vi.useFakeTimers();
  let done: () => void = () => {};
  const run = vi.fn(() => new Promise<void>((ok) => (done = ok)));
  const stop = repeat(run);
  await vi.advanceTimersByTimeAsync(5_000);
  expect(run).toHaveBeenCalledTimes(1);
  await vi.advanceTimersByTimeAsync(3_600_000);
  expect(run).toHaveBeenCalledTimes(1); // the first is still busy
  done();
  run.mockImplementation(() => Promise.reject(new Error("no Python")));
  await vi.advanceTimersByTimeAsync(3_600_000);
  expect(run).toHaveBeenCalledTimes(3);
  stop();
});

test("tells the page about the last update without private details", async () => {
  expect(await priceStatus(db(null), file())).toEqual({ page: 0, ran: "", problem: "", used: 0 });
  writeFileSync(join(folder, "preview.html"), "x");
  (await import("node:fs")).mkdirSync(join(folder, "eodhd"));
  writeFileSync(join(folder, "eodhd/refresh.json"), JSON.stringify({ ran: "2026-12-29T15:00:00+00:00", problem: "eod/A: status 402", used: { day: "2026-12-29", n: 7 }, fetched: { A: "x" } }));
  const s = await priceStatus(db({ built_at: "x" }), file(), Date.parse("2026-12-29T16:00:00Z"));
  expect(s).toMatchObject({ ran: "2026-12-29T15:00:00+00:00", problem: "eod/A: status 402", used: 7 });
  expect(s.page).toBeGreaterThan(0);
  expect(Object.keys(s)).toHaveLength(4);
  expect((await priceStatus(db({ built_at: "x" }), file(), Date.parse("2026-12-30T16:00:00Z"))).used).toBe(0);
});

test("accepts the new saved details only in their exact form", () => {
  const o = { sym: "A", q: 1, avg: 1, hi: 1, d: 1, p: "" };
  expect(cleanShares(JSON.stringify([{ ...o, on: "2026-12-24" }, o]))).toEqual([{ ...o, on: "2026-12-24" }, o]);
  for (const on of [5, "soon", "2026-12-24<b>"]) expect(cleanShares(JSON.stringify([{ ...o, on }]))).toBeNull();
  const p = { budget: 5, sharia: true };
  expect(cleanPlan(JSON.stringify({ ...p, s: ["PRL"] }))).toEqual({ ...p, s: ["PRL"] });
  for (const s of ["PRL", [5], ["a b"], Array(6).fill("A")]) expect(cleanPlan(JSON.stringify({ ...p, s }))).toBeNull();
});

test("a server without files takes the page and the last update from Supabase", async () => {
  expect(await sharePage(db(null), file())).toBeNull();
  expect(await sharePage(db({ html: "" }), file())).toBeNull();
  expect(await sharePage(db({ html: "CLOUD" }), file())).toBe("CLOUD");
  const row = { built_at: "2026-12-29T15:00:00Z", status: { ran: "2026-12-29T14:59:00Z", problem: "", used: { day: "2026-12-29", n: 9 } } };
  const now = Date.parse("2026-12-29T16:00:00Z");
  expect(await priceStatus(db(row), file(), now)).toEqual({ page: Date.parse(row.built_at), ran: row.status.ran, problem: "", used: 9 });
  writeFileSync(file(), "HERE");
  expect(await sharePage(db({ html: "CLOUD" }), file())).toBe("HERE");
});

test("remembers the emails that were read in the person's own row", async () => {
  expect(await mailMemory(db(null), "me").load()).toEqual({});
  await mailMemory(db(null), "me").save({});
  expect(kept).toEqual([{ id: "me", files: {} }]);
});
