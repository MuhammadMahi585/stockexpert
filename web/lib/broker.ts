/** Reads the broker's PDF files and works out which shares are owned. No guessing: a file that
 * looks different or does not add up is refused. */
export type Item = { x: number; y: number; str: string };
type Trade = [sym: string, q: number, money: number];
export type File =
  | { kind: "trades"; date: string; rows: Trade[] }
  | { kind: "owned"; date: string; rows: [sym: string, q: number][] };

const amount = (text = "") => {
  if (!/^-?[\d,]+(\.\d+)?$/.test(text)) throw new Error("not a number");
  return Number(text.replaceAll(",", ""));
};
const symbol = (text = "") => {
  if (!/^[A-Z0-9]{1,12}$/.test(text)) throw new Error("not a share");
  return text;
};
const iso = (text = "") => {
  const [, d, m, y] = /(\d{2})[-/](\d{2})[-/](\d{4})/.exec(text) ?? [];
  if (!y) throw new Error("no date");
  return `${y}-${m}-${d}`;
};

/** The lines of a page from top to bottom, each from left to right. */
function lines(page: Item[]): string[][] {
  const rows: Item[][] = [];
  for (const i of page.filter((i) => i.str.trim()).sort((a, b) => b.y - a.y)) {
    const row = rows.at(-1);
    if (row && row[0]!.y - i.y < 4) row.push(i); // a label can sit a little lower
    else rows.push([i]);
  }
  return rows.map((r) => r.sort((a, b) => a.x - b.x).map((i) => i.str.trim()));
}

export function readFile(pages: Item[][]): File {
  const all = pages.flatMap(lines);
  const sum = (rows: (Trade | [string, number])[]) => rows.reduce((a, r) => a + r[1], 0);
  const head = all.findIndex((r) => r[0] === "Item Symbol" || r.includes("Item Symbol"));
  if (head >= 0) {
    const date = iso(all.find((r) => /^As On /.test(r[0]!))?.[0]);
    const end = all.findIndex((r, i) => i > head && r[0] === "Total :");
    const rows = all.slice(head + 1, end).filter((r) => r.length >= 6 && r.at(-1) !== "Difference CDC")
      .map((r): [string, number] => [symbol(r[0]), amount(r[2])]);
    if (end < 0 || sum(rows) !== amount(all[end]![1])) throw new Error("the statement does not add up");
    return { kind: "owned", date, rows };
  }
  // A statement without a list of shares says nothing about what is owned.
  if (all.some((r) => r.includes("Statement Of Account"))) return { kind: "trades", date: "", rows: [] };
  const date = iso(all.find((r) => r[0] === "Trade Date")?.[1]);
  const rows = all.filter((r) => /^\d{6,10}$/.test(r[0]!)).map((r): Trade => {
    if (r.length !== 12) throw new Error("a trade looks different");
    const money = amount(r[11]);
    return [symbol(r[3]), amount(r[4]) * Math.sign(money), Math.abs(money)];
  });
  const total = all.find((r) => r[0] === "Grand Total :");
  if (!rows.length || !total || sum(rows) !== amount(total[1])) throw new Error("the trades do not add up");
  return { kind: "trades", date, rows };
}

/** The shares owned after all files. The average price includes the broker's costs. */
export function holdings(files: File[]) {
  const own = new Map<string, { q: number; avg: number; since: string }>();
  const seen = new Set<string>();
  const odd = new Set<string>();
  // On the same day, trades come before the statement of that day.
  const order = (f: File) => f.date + (f.kind === "owned" ? "b" : "a");
  for (const f of [...files].sort((a, b) => (order(a) < order(b) ? -1 : 1))) {
    if (f.kind === "owned") {
      const kept = new Map(own);
      own.clear();
      odd.clear();
      for (const [sym, q] of f.rows) {
        const had = kept.get(sym);
        seen.add(sym);
        own.set(sym, { q, avg: had?.avg ?? 0, since: had?.since ?? f.date });
      }
      continue;
    }
    // Buys first, because a share can be bought and sold on the same day.
    for (const [sym, q, money] of [...f.rows].sort((a, b) => b[1] - a[1])) {
      seen.add(sym);
      const had = own.get(sym) ?? { q: 0, avg: 0, since: f.date };
      const left = had.q + q;
      if (left < 0) odd.add(sym);
      if (left <= 0) own.delete(sym);
      else own.set(sym, { ...had, q: left, avg: q > 0 ? (had.q * had.avg + money) / left : had.avg });
    }
  }
  return {
    own: [...own].map(([sym, o]) => ({ sym, q: o.q, avg: Math.round(o.avg * 100) / 100, since: o.since })),
    seen: [...seen],
    odd: [...odd],
  };
}
