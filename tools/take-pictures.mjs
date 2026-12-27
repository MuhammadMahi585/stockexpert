// Takes the pictures for README.md and the SDD from the made-up pages of make-sample-page.py.
// Run from the main folder, with the website running for the sign-in page:
// node tools/take-pictures.mjs FOLDER
import { spawn } from "node:child_process";
import { mkdtempSync, readFileSync, rmSync, writeFileSync } from "node:fs";
import { createServer } from "node:http";
import { tmpdir } from "node:os";
import { join } from "node:path";

const EDGE = "C:/Program Files (x86)/Microsoft/Edge/Application/msedge.exe";
const folder = process.argv[2];
const news = JSON.parse(readFileSync(join(folder, "data/news.json"), "utf8"));
const site = createServer((ask, reply) => {
  if (ask.url === "/shares/news")
    return reply.end(JSON.stringify({ at: Date.now(), news, missing: [], prices: { page: 0, ran: new Date().toISOString(), problem: "", used: 17 } }));
  if (ask.url !== "/shares") return reply.writeHead(204).end();
  reply.setHeader("Content-Type", "text/html; charset=utf-8");
  reply.end(readFileSync(join(folder, "data/preview.html")));
}).listen(0, "localhost");
await new Promise((ok) => site.once("listening", ok));
const base = `http://localhost:${site.address().port}/shares`;

const profile = mkdtempSync(join(tmpdir(), "pictures-"));
const edge = spawn(EDGE, ["--headless=new", "--remote-debugging-port=0", `--user-data-dir=${profile}`, "--no-first-run", "--inprivate", "--disable-features=msImplicitSignin", "--hide-scrollbars", "about:blank"], { stdio: ["ignore", "ignore", "pipe"] });
const port = await new Promise((ok) => edge.stderr.on("data", (d) => { const m = /127\.0\.0\.1:(\d+)/.exec(d); if (m) ok(m[1]); }));
const tab = (await (await fetch(`http://127.0.0.1:${port}/json`)).json()).find((t) => t.type === "page");
const line = new WebSocket(tab.webSocketDebuggerUrl);
await new Promise((ok) => (line.onopen = ok));
let id = 0;
const waiting = new Map();
line.onmessage = (m) => { const r = JSON.parse(m.data); waiting.get(r.id)?.(r.result); };
const ask = (method, params = {}) => new Promise((ok) => { waiting.set(++id, ok); line.send(JSON.stringify({ id, method, params })); });
const wait = (ms) => new Promise((ok) => setTimeout(ok, ms));

// name, page, part of the page to start at, phone
const LIST = [
  ["home", "home"], ["short-term", "short"], ["long-term", "long"], ["dividends", "income"],
  ["portfolio", "mine"], ["advice", "mine", "#msum"], ["buying-plan", "mine", "#bplan"], ["possible-result", "mine", ".bh:nth-of-type(2)"],
  ["news", "news"], ["companies", "companies"], ["all-shares", "shares"], ["system", "system"],
  ["company", "stock/S008"], ["sign-in", null],
  ["phone-home", "home", null, true], ["phone-portfolio", "mine", null, true], ["phone-plan", "mine", ".buy", true],
];
for (const [name, page, part, phone] of LIST) {
  await ask("Emulation.setDeviceMetricsOverride", phone ? { width: 390, height: 780, deviceScaleFactor: 1.6, mobile: true } : { width: 1280, height: 800, deviceScaleFactor: 1.25, mobile: false });
  await ask("Page.navigate", { url: "about:blank" });
  await ask("Page.navigate", { url: page === null ? "http://localhost:3000/signin" : `${base}#${page}` });
  await wait(1500);
  if (part) {
    await ask("Runtime.evaluate", { expression: `document.querySelector(${JSON.stringify(part)}).scrollIntoView();scrollBy(0,-16)` });
    await wait(300);
  }
  if (page === null) {
    // The browser may fill in a saved email and password. They must never be in a picture.
    const clear = "[...document.querySelectorAll('input:not([type=hidden])')].map((i) => (i.value = '', i.matches(':autofill'))).some(Boolean)";
    const { result } = await ask("Runtime.evaluate", { expression: clear, returnByValue: true });
    if (result.value !== false) throw new Error("the sign-in page was filled in by the browser");
  }
  const { data } = await ask("Page.captureScreenshot", { format: "jpeg", quality: 82 });
  writeFileSync(`assets/readme/${name}.jpg`, Buffer.from(data, "base64"));
}
console.log(LIST.length, "pictures");
await ask("Browser.close");
line.close();
site.close();
await wait(1500);
rmSync(profile, { recursive: true, force: true, maxRetries: 5 });
