/** Keeps the saved prices fresh while the website is running. The work is done by tools/update-prices.py. */
import { execFile } from "node:child_process";
import { existsSync } from "node:fs";
import { readFile, rename, stat, writeFile } from "node:fs/promises";
import { join } from "node:path";
import type { SupabaseClient } from "@supabase/supabase-js";

const MINUTE = 60_000;
const MONTH = 30 * 24 * 60 * MINUTE;
const home = () => join(/* turbopackIgnore: true */ process.cwd(), "..");
/** Tests use their own page, and must not touch the real data. */
const real = () => !process.env.SHARES_PAGE;

const read = async (file: string) => {
  try {
    return JSON.parse(await readFile(/* turbopackIgnore: true */ file, "utf8"));
  } catch {
    return {};
  }
};

let turn: Promise<void> = Promise.resolve();

/** Notes which shares people own, without whose they are. Their prices are updated first. */
export function watch(symbols: string[], folder = real() ? join(home(), "data") : "", now = Date.now()) {
  if (!folder) return Promise.resolve();
  return (turn = turn.then(async () => {
    const file = join(folder, "watch.json");
    const old: Record<string, string> = await read(file);
    const seen = Object.fromEntries(Object.entries(old).filter(([, d]) => now - Date.parse(d) < MONTH));
    for (const s of symbols) if (/^[A-Z0-9]{1,12}$/.test(s)) seen[s] = new Date(now).toISOString().slice(0, 10);
    if (JSON.stringify(seen) === JSON.stringify(old)) return;
    await writeFile(`${file}.part`, JSON.stringify(seen));
    await rename(`${file}.part`, file);
  }).catch(() => {}));
}

/** Runs at the start and every half hour. A run that is still busy is not started again. */
export function repeat(run: () => Promise<void>, every = 30 * MINUTE) {
  let busy = false;
  const go = async () => {
    if (busy) return;
    busy = true;
    await run().catch((e: Error) => console.error("The price update did not run:", e.message));
    busy = false;
  };
  const first = setTimeout(go, 3_000);
  const timer = setInterval(go, every);
  return () => (clearTimeout(first), clearInterval(timer));
}

export function keepPricesFresh() {
  const model = join(home(), "jobs", "model");
  const python = ["Scripts/python.exe", "bin/python"].map((p) => join(model, ".venv", p)).find((p) => existsSync(p));
  if (!real() || !python) return;
  repeat(() => new Promise((ok, no) => {
    const args = [join(home(), "tools", "update-prices.py")];
    execFile(python, args, { cwd: home(), timeout: 10 * MINUTE, windowsHide: true }, (error, out) => {
      if (out.trim()) console.log(out.trim());
      // Only the exit code: the full message could hold private details.
      return error ? no(new Error(`exit code ${error.code}`)) : ok();
    });
  }));
}

const pageFile = () => process.env.SHARES_PAGE || join(home(), "data", "preview.html");

/** The share pages from this computer. A server without files gets them from Supabase, where the
 * daily job saves them. */
export async function sharePage(db: SupabaseClient, file = pageFile()): Promise<string | null> {
  const here = await readFile(/* turbopackIgnore: true */ file, "utf8").catch(() => null);
  if (here !== null) return here;
  const { data } = await db.from("share_page").select("html").maybeSingle();
  return data?.html || null;
}

/** When the page was last built and how the last update went. */
export async function priceStatus(db: SupabaseClient, file = pageFile(), now = Date.now()) {
  let page = await stat(/* turbopackIgnore: true */ file).then((s) => s.mtimeMs, () => 0);
  let status = page ? await read(join(file, "..", "eodhd", "refresh.json")) : {};
  if (!page) {
    const { data } = await db.from("share_page").select("built_at, status").maybeSingle();
    page = Date.parse(data?.built_at ?? "") || 0;
    status = data?.status ?? {};
  }
  const { ran = "", problem = "", used = {} } = status;
  return { page, ran, problem, used: used.day === new Date(now).toISOString().slice(0, 10) ? used.n : 0 };
}
