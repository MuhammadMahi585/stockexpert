// Free EODHD quality check. Run from the stockexpert folder:
//   node --env-file=.env tools/check-data.mjs
// Uses about 103 API calls. Finished downloads are kept in data/eodhd, so it can be re-run after a daily limit.
import fs from 'node:fs';
const KEY = process.env.EODHD_API_KEY;
const BASE = process.env.EODHD_BASE_URL ?? 'https://eodhd.com/api';
const CACHE = process.env.CHECK_CACHE_DIR ?? 'data/eodhd';
const MUST = ['HUBC', 'ENGROH', 'OGDC', 'LUCK', 'HBL', 'SYS', 'MEBL'];
if (!KEY) { console.error('No key found. Copy .env.example to .env and paste your EODHD key into it.'); process.exit(1); }
fs.mkdirSync(CACHE, { recursive: true });
const ref = JSON.parse(fs.readFileSync(process.env.CHECK_REFERENCE ?? 'data/reference.json', 'utf8'));
let limited = false;

async function get(name, path, params = {}) {
  const file = `${CACHE}/${name}.json`;
  if (fs.existsSync(file)) return JSON.parse(fs.readFileSync(file, 'utf8'));
  if (limited) return { failed: 'daily limit' };
  const url = `${BASE}/${path}?${new URLSearchParams({ ...params, fmt: 'json', api_token: KEY })}`;
  try {
    const res = await fetch(url, { signal: AbortSignal.timeout(20000) });
    if (res.status === 402 || res.status === 429) { limited = true; return { failed: 'daily limit' }; }
    if (!res.ok) return { failed: `HTTP ${res.status}` };
    const body = await res.json();
    if (!Array.isArray(body)) return { failed: 'unexpected reply' };
    fs.writeFileSync(file, JSON.stringify(body));
    return body;
  } catch (e) { return { failed: e.name }; } // never print the URL: it contains the key
}

const active = await get('active', 'exchange-symbol-list/KAR');
if (active.failed) { console.error(`Could not read the Karachi list: ${active.failed}`); process.exit(1); }
const delisted = await get('delisted', 'exchange-symbol-list/KAR', { delisted: 1 });
const indices = await get('indices', 'exchange-symbol-list/INDX');

const from = new Date(Date.parse(ref.date) - 360 * 864e5).toISOString().slice(0, 10);
const order = [...ref.stocks].sort((a, b) => MUST.includes(b.symbol) - MUST.includes(a.symbol));
const got = [];
const queue = [...order];
await Promise.all(Array.from({ length: 5 }, async () => {
  while (queue.length) { const s = queue.shift(); got.push({ ...s, bars: await get(`eod-${s.symbol}`, `eod/${s.symbol}.KAR`, { from }) }); }
}));

const ok = got.filter(s => Array.isArray(s.bars) && s.bars.length);
const waiting = got.filter(s => s.bars.failed === 'daily limit');
const missing = got.filter(s => !ok.includes(s) && !waiting.includes(s));
// A trading day is a date on which more than half of the downloaded stocks have a bar.
const count = new Map();
for (const s of ok) for (const b of s.bars) count.set(b.date, (count.get(b.date) ?? 0) + 1);
const days = [...count].filter(([, n]) => n > ok.length / 2).map(([d]) => d).sort();

const problems = { price: [], stale: [], gaps: [], jumps: [], invalid: [] };
for (const s of ok) {
  const dates = new Set(s.bars.map(b => b.date));
  const at = s.bars.find(b => b.date === ref.date);
  if (!at) problems.stale.push(`${s.symbol} (last ${s.bars.at(-1).date})`);
  else if (Math.abs(at.close / s.close - 1) > 0.005) problems.price.push(`${s.symbol} ${at.close} vs PSX ${s.close}`);
  const expected = days.filter(d => d >= s.bars[0].date);
  const gap = expected.filter(d => !dates.has(d)).length;
  if (gap / Math.max(expected.length, 1) > 0.02) problems.gaps.push(`${s.symbol} (${gap} days)`);
  if (dates.size !== s.bars.length || s.bars.some(b => !(b.close > 0) || b.high < b.low)) problems.invalid.push(s.symbol);
  if (s.bars.some((b, i) => i && Math.abs(b.adjusted_close / s.bars[i - 1].adjusted_close - 1) > 0.15)) problems.jumps.push(s.symbol);
}
const show = a => a.length ? `${a.length}: ${a.slice(0, 12).join(', ')}` : 'none';
const kse = Array.isArray(indices) ? indices.filter(i => /KSE|Karachi|Pakistan/i.test(`${i.Code} ${i.Name}`)).map(i => i.Code) : [];
const total = ref.stocks.length;
console.log(`Karachi tickers: ${active.length} active, ${Array.isArray(delisted) ? delisted.length : '?'} delisted`);
console.log(`Benchmark index: ${kse.join(', ') || 'not found'}`);
console.log(`KSE-100 stocks:  ${ok.length} of ${total} downloaded, ${days.length} trading days`);
console.log(`Missing:         ${show(missing.map(s => `${s.symbol} (${s.bars.failed ?? 'empty'})`))}`);
console.log(`Wrong price:     ${show(problems.price)}`);
console.log(`Not current:     ${show(problems.stale)}`);
console.log(`Gaps over 2%:    ${show(problems.gaps)}`);
console.log(`Invalid rows:    ${show(problems.invalid)}`);
console.log(`Jumps over 15%:  ${show(problems.jumps)}  (review by hand)`);
if (waiting.length) { console.log(`\nINCOMPLETE: daily limit reached with ${waiting.length} stocks left. Run the same command tomorrow.`); process.exit(2); }
const bad = new Set([...problems.price, ...problems.stale, ...problems.gaps, ...problems.invalid].map(x => x.split(' ')[0]));
const good = ok.filter(s => !bad.has(s.symbol));
const lost = MUST.filter(m => ref.stocks.some(s => s.symbol === m) && !good.some(s => s.symbol === m));
const pass = good.length >= 0.95 * total && lost.length === 0;
console.log(`\n${pass ? 'PASS' : 'FAIL'}: ${good.length} of ${total} stocks are clean${lost.length ? `; problems with ${lost.join(', ')}` : ''}.`);
process.exit(pass ? 0 : 3);
