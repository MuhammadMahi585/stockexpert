// One-off: turns a saved PSX screener page into the reference list used by check-data.mjs.
import fs from 'node:fs';
const [,, input, date] = process.argv;
const rows = [...fs.readFileSync(input, 'utf8').matchAll(/<tr[^>]*>([\s\S]*?)<\/tr>/g)]
  .map(m => [...m[1].matchAll(/<td[^>]*>([\s\S]*?)<\/td>/g)].map(x => x[1].replace(/<[^>]*>/g, '').trim()))
  .filter(r => r.length > 5 && r[2].split(',').map(s => s.trim()).includes('KSE100'));
fs.writeFileSync('data/reference.json', JSON.stringify({ date, stocks: rows.map(r => ({ symbol: r[0], close: Number(r[4].replace(/,/g, '')) })) }, null, 1));
console.log(rows.length, 'reference stocks');
