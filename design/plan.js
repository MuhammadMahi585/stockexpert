/* The 3-month buying plan. Plain calculations with no page code, so they can be tested alone. */
(root => {
  const COST = 0.005, MOST = 5, PER_SECTOR = 2, SHARE_CAP = 0.25, SECTOR_CAP = 0.35;

  /* Which shares pass every check, best score first. The score mixes trend, dividends and
     steadiness. This mix is not proven on past years yet, and the page says so. */
  function choose({ rows, owned, budget, sharia, divs }) {
    if (!(budget > 0)) return [];
    const total = budget + owned.reduce((a, o) => a + o.q * o.s.price, 0);
    const has = test => owned.filter(o => test(o.s)).reduce((a, o) => a + o.q * o.s.price, 0) / total;
    const calmer = s => rows.filter(x => x.sd > s.sd).length / rows.length * 100;
    const good = rows.filter(s => s.h1 && s.h12 && s.risk !== 'High' && s.above > 0 && s.traded >= 1e6
      && (!sharia || s.sha === 'yes') && s.price * (1 + COST) <= budget / 3
      && has(x => x.sym === s.sym) < SHARE_CAP && has(x => x.sec === s.sec) < SECTOR_CAP)
      .map(s => {
        const y = (divs[s.sym] || {}).yield || 0;
        return { s, yield: y, score: .35 * s.h1.score + .3 * s.h12.score + .2 * Math.min(y, .12) / .12 * 100 + .15 * calmer(s),
          room: has(x => x.sym === s.sym) ? total * SHARE_CAP - total * has(x => x.sym === s.sym) : Infinity };
      }).sort((a, b) => b.score - a.score || (a.s.sym < b.s.sym ? -1 : 1));
    const picked = [], sectors = {};
    for (const x of good) {
      if (picked.length === MOST) break;
      if ((sectors[x.s.sec] || 0) >= PER_SECTOR) continue;
      sectors[x.s.sec] = (sectors[x.s.sec] || 0) + 1;
      picked.push(x);
    }
    return picked;
  }

  /* How many whole shares to buy in each of the 3 months. Calmer shares get more money. */
  function share(picks, budget) {
    if (!picks.length || !(budget > 0)) return [];
    const sum = picks.reduce((a, x) => a + 1 / x.s.sd, 0);
    const buys = picks.map(x => ({ ...x, want: Math.min(x.room, budget / x.s.sd / sum), q: [0, 0, 0], held: 0 }));
    let cash = 0;
    for (let m = 0; m < 3; m++) {
      cash += budget / 3;
      for (;;) {
        const next = buys.filter(b => b.s.price * (1 + COST) <= cash && b.want - b.held > b.s.price / 2)
          .sort((a, b) => a.held / a.want - b.held / b.want)[0];
        if (!next) break;
        // Large budgets buy in steps, so this stays quick.
        const step = Math.floor(Math.min(cash, budget / 60) / (next.s.price * (1 + COST)));
        const n = Math.max(1, Math.min(step, Math.round((next.want - next.held) / next.s.price)));
        next.q[m] += n;
        next.held += n * next.s.price;
        cash -= n * next.s.price * (1 + COST);
      }
    }
    return buys.filter(b => b.held > 0).map(({ want, held, room, ...b }) => b);
  }

  /* What the whole portfolio could be worth after 3 months (63 trading days). The middle keeps
     prices where they are and adds the dividends paid in the same months last year. The range
     replays real days of the last year, with each share's average rise or fall taken out. */
  function outlook({ owned, buys, budget, months, divs }) {
    const all = [...owned.map(o => ({ s: o.s, q: [o.q, 0, 0] })), ...buys];
    const now = owned.reduce((a, o) => a + o.q * o.s.price, 0), cost = owned.reduce((a, o) => a + o.q * o.avg, 0);
    const spent = buys.reduce((a, b) => a + (b.q[0] + b.q[1] + b.q[2]) * b.s.price, 0), costs = spent * COST;
    let dividends = 0;
    for (const h of all) {
      const d = divs[h.s.sym];
      if (d && d.payments) months.forEach((k, j) => {
        if (d.months.includes(k)) dividends += d.paid / d.payments * h.q.slice(0, j + 1).reduce((a, n) => a + n, 0);
      });
    }
    const middle = now + budget - costs + dividends, runs = [];
    const moves = all.map(h => {
      const p = h.s.hist, r = p.slice(1).map((v, i) => v / p[i] - 1), mean = r.reduce((a, v) => a + v, 0) / (r.length || 1);
      return r.map(v => v - mean).reverse(); // newest first, so all shares use the same days
    });
    const days = Math.min(...moves.map(r => r.length));
    if (all.length && days >= 60) {
      let seed = 20261227;
      const random = () => (seed = seed * 16807 % 2147483647) / 2147483647;
      for (let run = 0; run < 1500; run++) {
        const start = [];
        for (let b = 0; b < 13; b++) start.push(Math.floor(random() * (days - 4)));
        let change = 0;
        all.forEach((h, i) => {
          let v = h.q[0] * h.s.price;
          for (let t = 0; t < 63; t++) {
            if (t === 21) v += h.q[1] * h.s.price;
            if (t === 42) v += h.q[2] * h.s.price;
            v *= 1 + moves[i][start[Math.floor(t / 5)] + t % 5];
          }
          change += v - (h.q[0] + h.q[1] + h.q[2]) * h.s.price;
        });
        runs.push(change);
      }
      runs.sort((a, b) => a - b);
    }
    const at = k => middle + (runs.length ? runs[Math.floor(k * runs.length)] : 0), start = now + budget;
    return { now, soFar: now - cost, spent, costs, cash: budget - spent - costs, dividends, start, middle, low: at(.1), high: at(.9),
      loss: runs.length ? runs.filter(c => middle + c < start).length / runs.length : null };
  }

  /* Prices of one share, also the days that the other shares do not have yet. */
  const all = s => [...s.hist, ...(s.newer || []).map(x => x[1])];

  /* The numbers at the top of My portfolio. `divs` holds what each share paid in 12 months. */
  function summary(owned, divs) {
    if (!owned.length) return null;
    const sum = f => owned.reduce((a, o) => a + f(o), 0), value = sum(o => o.q * o.s.price), cost = sum(o => o.q * o.avg);
    const day = sum(o => { const p = all(o.s).slice(-2); return p.length < 2 ? 0 : o.q * o.s.price * (1 - p[0] / p[1]); });
    const dividends = sum(o => o.q * ((divs[o.s.sym] || {}).paid || 0));
    const parts = owned.map(o => ({ s: o.s, gain: o.q * (o.s.price - o.avg), change: o.avg ? o.s.price / o.avg - 1 : null, part: o.q * o.s.price / value }));
    const order = parts.filter(x => x.change !== null).sort((a, b) => b.change - a.change), sectors = {};
    for (const x of parts) sectors[x.s.sec] = (sectors[x.s.sec] || 0) + x.part;
    const [name, part] = Object.entries(sectors).sort((a, b) => b[1] - a[1])[0];
    return { value, cost, gain: value - cost, change: cost ? value / cost - 1 : null, day, dividends,
      best: order[0], worst: order[order.length - 1], top: [...parts].sort((a, b) => b.part - a.part)[0], sector: { name, part } };
  }

  /* Shares typed by hand: counts the trading days since they were saved and keeps the highest price. */
  function catchUp(o, s, dates) {
    const next = { ...o, on: s.on };
    if (!o.on || o.on >= s.on) return next;
    const days = dates.map((d, i) => [d, s.hist[s.hist.length - dates.length + i]]).concat(s.newer || []).filter(x => x[0] > o.on && x[1]);
    return { ...next, d: o.d + days.length, hi: Math.max(o.hi, ...days.map(x => x[1])) };
  }
  Object.assign(root, { choose, share, outlook, summary, catchUp });
})(globalThis);
