/** Attacks on the finished website. It runs on this computer against a pretend Supabase. */
import { execFileSync, spawn, type ChildProcess } from "node:child_process";
import { readdirSync, readFileSync, rmSync, writeFileSync } from "node:fs";
import { createServer } from "node:net";
import type { AddressInfo } from "node:net";
import { join } from "node:path";
import { afterAll, beforeAll, beforeEach, describe, expect, test } from "vitest";
import { fakeSupabase } from "./fake-supabase";

const root = join(import.meta.dirname, "..");
const next = join(root, "node_modules/next/dist/bin/next");
const DIST = ".next-test";
const PAGE = join(root, ".next-test-page.html");
const GOOD = "correct horse 42";
const PAGES = ["/signin", "/signup", "/forgot", "/reset", "/confirm"];
let fake: Awaited<ReturnType<typeof fakeSupabase>>;
let site: string;
let program: ChildProcess;
let output = "";

/** A browser that keeps cookies. */
class Visitor {
  jar = new Map<string, string>();
  last: string[] = [];
  async go(path: string, init: RequestInit = {}) {
    const headers = new Headers(init.headers);
    if (this.jar.size) headers.set("cookie", [...this.jar].map(([k, v]) => `${k}=${v}`).join("; "));
    const reply = await fetch(site + path, { redirect: "manual", ...init, headers });
    this.last = reply.headers.getSetCookie();
    for (const c of this.last) {
      const [, name, value] = /^([^=]+)=([^;]*)/.exec(c)!;
      if (value === "" || /max-age=0/i.test(c)) this.jar.delete(name!);
      else this.jar.set(name!, value!);
    }
    return reply;
  }
  /** Sends the form on a page as a browser without JavaScript does. */
  async send(path: string, fields: Record<string, string>, extra: RequestInit = {}, which = 0, page?: string) {
    const html = page ?? (await (await this.go(path)).text());
    const form = html.match(/<form[\s\S]*?<\/form>/g)?.[which];
    if (!form) return { status: 0, html, where: null };
    const data = new FormData();
    for (const [tag] of form.matchAll(/<input[^>]*type="hidden"[^>]*>/g)) {
      const at = (n: string) => (new RegExp(` ${n}="([^"]*)"`).exec(tag)?.[1] ?? "").replaceAll("&quot;", '"').replaceAll("&amp;", "&");
      data.append(at("name"), at("value"));
    }
    for (const [k, v] of Object.entries(fields)) data.set(k, v);
    const reply = await this.go(path, {
      method: "POST", body: data, ...extra, headers: { origin: site, ...extra.headers },
    });
    return { status: reply.status, html: await reply.text(), where: reply.headers.get("location") };
  }
  signIn(email: string, password = GOOD) {
    return this.send("/signin", { email, password });
  }
}

const alertText = (html: string) => /role="alert">([^<]*)</.exec(html)?.[1] ?? "";
const statusText = (html: string) => /role="status">([\s\S]*?)<\/div>/.exec(html)?.[1] ?? "";

beforeAll(async () => {
  fake = await fakeSupabase();
  const port = await new Promise<number>((done) => {
    const s = createServer().listen(0, "127.0.0.1", () => {
      const p = (s.address() as AddressInfo).port;
      s.close(() => done(p));
    });
  });
  writeFileSync(PAGE, `<html><style>b{}</style><script>window.REAL=1</script><a href="#signin">Sign out</a><p>SHARE PAGES</p></html>`);
  const env = {
    SHARES_PAGE: PAGE,
    ...process.env, NODE_ENV: "production" as const, NEXT_DIST: DIST, NEXT_TELEMETRY_DISABLED: "1",
    SUPABASE_URL: fake.url, SUPABASE_PUBLISHABLE_KEY: "sb_publishable_test",
    ADMIN_EMAIL: "ali@example.com", GMAIL_APP_PASSWORD: "",
    DATABASE_URL: "postgresql://CANARY-SECRET", SUPABASE_SERVICE_KEY: "CANARY-SECRET",
  };
  execFileSync(process.execPath, [next, "build"], { cwd: root, env, stdio: "pipe" });
  site = `http://localhost:${port}`;
  program = spawn(process.execPath, [next, "start", "-p", String(port)], { cwd: root, env });
  program.stdout!.on("data", (d) => (output += d));
  program.stderr!.on("data", (d) => (output += d));
  for (let i = 0; i < 100; i++) {
    if (await fetch(site + "/signin").then((r) => r.ok, () => false)) return;
    await new Promise((r) => setTimeout(r, 200));
  }
  throw new Error("the website did not start: " + output);
}, 180_000);

afterAll(() => {
  program?.kill();
  fake?.close();
  rmSync(PAGE, { force: true });
  rmSync(join(root, DIST), { recursive: true, force: true });
});

beforeEach(() => {
  fake.users.length = 0;
  fake.calls.length = 0;
  fake.invited.clear();
  for (const e of ["ali@example.com", "bilal@example.com"]) {
    fake.invited.add(e);
    fake.users.push({ id: crypto.randomUUID(), email: e, password: GOOD, confirmed: true, name: "", shares: [], plan: {} });
  }
  fake.invited.add("new@example.com");
});

describe("every page", () => {
  test.each([...PAGES, "/", "/nothing-here"])("%s has the security rules", async (path) => {
    const reply = await new Visitor().go(path);
    const h = reply.headers;
    const csp = h.get("content-security-policy")!;
    expect(csp).toContain("frame-ancestors 'none'");
    expect(csp).not.toMatch(/unsafe-(inline|eval)/);
    expect(h.get("x-frame-options")).toBe("DENY");
    expect(h.get("x-content-type-options")).toBe("nosniff");
    expect(h.get("referrer-policy")).toBe("no-referrer");
    expect(h.get("strict-transport-security")).toContain("max-age=31536000");
    expect(h.get("cache-control")).toContain("no-store");
    expect(h.get("x-powered-by")).toBeNull();
  });

  test("scripts carry a code that changes on every visit", async () => {
    const seen = new Set<string>();
    for (let i = 0; i < 3; i++) {
      const reply = await new Visitor().go("/signin");
      const code = /'nonce-([^']+)'/.exec(reply.headers.get("content-security-policy")!)![1]!;
      const scripts = (await reply.text()).match(/<script[^>]*>/g)!;
      expect(scripts.length).toBeGreaterThan(0);
      for (const s of scripts) expect(s).toContain(`nonce="${code}"`);
      seen.add(code);
    }
    expect(seen.size).toBe(3);
  });

  test("private files cannot be opened", async () => {
    for (const p of ["/.env", "/../.env", "/%2e%2e/.env", "/..%5c.env", "/.git/config", "/package.json", "/next.config.ts", "/_next/static/../../../.env", "/.next/BUILD_ID"]) {
      const reply = await new Visitor().go(p);
      expect(reply.status, p).toBeGreaterThanOrEqual(300);
      expect(await reply.text()).not.toMatch(/CANARY|DATABASE_URL|repositoryformat|"dependencies"/);
    }
  });

  test("no secret is in the files sent to browsers", () => {
    const all = readdirSync(join(root, DIST, "static"), { recursive: true, withFileTypes: true });
    const files = all.filter((f) => f.isFile() && /\.(js|css|map)$/.test(f.name));
    expect(files.length).toBeGreaterThan(0);
    for (const f of files)
      expect(readFileSync(join(f.parentPath, f.name), "utf8")).not.toMatch(/CANARY|sb_secret|DATABASE_URL|SERVICE_KEY|GMAIL|ADMIN_EMAIL/);
  });
});

describe("sign in", () => {
  test("works and shows only the person's own account", async () => {
    const v = new Visitor();
    expect(await v.signIn(" Ali@Example.com ")).toMatchObject({ status: 303, where: "/shares" });
    const cookies = v.last.filter((c) => c.startsWith("sb-") && !/max-age=0/i.test(c));
    expect(cookies.length).toBeGreaterThan(0);
    for (const c of cookies) {
      expect(c).toMatch(/httponly/i);
      expect(c).toMatch(/secure/i);
      expect(c).toMatch(/samesite=lax/i);
    }
    const html = await (await v.go("/")).text();
    expect(html).toContain("ali@example.com");
    expect(html).not.toContain("bilal@example.com");
  });

  test("a wrong password and an unknown email look the same", async () => {
    const wrong = await new Visitor().signIn("ali@example.com", "wrong");
    const unknown = await new Visitor().signIn("nobody@example.com", "wrong");
    expect(alertText(wrong.html)).toBe("The email or password is wrong.");
    expect(alertText(unknown.html)).toBe(alertText(wrong.html));
    expect(unknown.status).toBe(wrong.status);
  });

  test.each(["' or 1=1 --", '{"$ne":null}', "ali@example.com' --", "a".repeat(5000) + "@x.pk"])(
    "a trick in the email field does nothing: %.20s", async (email) => {
      expect(alertText((await new Visitor().signIn(email)).html)).toBe("The email or password is wrong.");
      expect(fake.calls).not.toContain("POST /auth/v1/token");
    });

  test("home is closed to visitors and to forged sign-ins", async () => {
    expect((await new Visitor().go("/")).headers.get("location")).toBe("/signin");
    const v = new Visitor();
    await v.signIn("ali@example.com");
    const [name, value] = [...v.jar].find(([k]) => k.startsWith("sb-"))!;
    const data = JSON.parse(Buffer.from(value.replace("base64-", ""), "base64url").toString());
    const [h, p, s] = data.access_token.split(".");
    const claims = { ...JSON.parse(Buffer.from(p, "base64url").toString()), sub: fake.users[1]!.id, email: "bilal@example.com" };
    const none = Buffer.from('{"alg":"none"}').toString("base64url");
    const changed = Buffer.from(JSON.stringify(claims)).toString("base64url");
    for (const token of [`${h}.${changed}.${s}`, `${none}.${changed}.`]) {
      const thief = new Visitor();
      thief.jar.set(name, "base64-" + Buffer.from(JSON.stringify({ ...data, access_token: token })).toString("base64url"));
      const reply = await thief.go("/");
      expect(await reply.text()).not.toContain("bilal@example.com");
      expect(reply.status).toBe(307);
    }
    const broken = new Visitor();
    broken.jar.set(name, "base64-%%%%");
    expect((await broken.go("/")).status).toBe(307);
  });

  test("signing out really ends the session, even for a copied cookie", async () => {
    const v = new Visitor();
    await v.signIn("ali@example.com");
    const thief = new Visitor();
    thief.jar = new Map(v.jar);
    expect((await v.send("/", {})).where).toBe("/signin");
    expect(v.jar.size).toBe(0);
    expect((await thief.go("/")).status).toBe(307);
  });

  test("nobody can be sent to another website", async () => {
    for (const q of ["?next=https://evil.example", "?redirect=//evil.example", "?returnTo=/\\evil.example"]) {
      const v = new Visitor();
      const r = await v.send("/signin" + q, { email: "ali@example.com", password: GOOD });
      expect(r.where).toBe("/shares");
    }
  });
});

describe("requests from other websites", () => {
  test.each(["https://evil.example", "null"])("a form sent from %s is refused", async (origin) => {
    const v = new Visitor();
    await v.signIn("ali@example.com");
    const r = await v.send("/", { name: "hacked" }, { headers: { origin } }, 1);
    expect(r.status).toBeGreaterThanOrEqual(400);
    expect(fake.users[0]!.name).toBe("");
  });

  test("a very large request is refused", async () => {
    const r = await new Visitor().send("/signin", { email: "ali@example.com", password: "x".repeat(300_000) });
    expect(r.status).toBeGreaterThanOrEqual(400);
    expect(fake.calls).not.toContain("POST /auth/v1/token");
  });
});

describe("sign up", () => {
  const fields = (email: string) => ({ email });

  test("gives everyone the same answer", async () => {
    const answers = new Set<string>();
    for (const e of ["new@example.com", "stranger@example.com", "ali@example.com"]) {
      const r = await new Visitor().send("/signup", fields(e));
      expect(statusText(r.html)).toContain("Check your email");
      answers.add(`${r.status} ${statusText(r.html)}`);
    }
    expect(answers.size).toBe(1);
    expect(fake.users.map((u) => u.email)).not.toContain("stranger@example.com");
    expect(output).not.toMatch(/stranger@example\.com|correct horse/);
  });

  test("an existing password is not replaced", async () => {
    await new Visitor().send("/signup", { ...fields("ali@example.com"), password: "attacker pass 99" });
    expect(fake.users[0]!.password).toBe(GOOD);
  });

  test("a password chosen by a stranger before the owner opens the link is useless", async () => {
    const stranger = "attacker pass 99";
    await fetch(fake.url + "/auth/v1/signup", { method: "POST", body: JSON.stringify({ email: "new@example.com", password: stranger }) });
    const owner = new Visitor();
    await owner.send("/confirm?type=email&token_hash=signup-token-0123456789-new", {});
    await owner.send("/reset", { password: GOOD, again: GOOD });
    expect((await new Visitor().signIn("new@example.com", stranger)).where).toBeNull();
    expect((await new Visitor().signIn("new@example.com")).where).toBe("/shares");
  });

  test("the new person can sign in after opening the link, once", async () => {
    await new Visitor().send("/signup", fields("new@example.com"));
    const path = "/confirm?type=email&token_hash=signup-token-0123456789-new";
    await new Visitor().go(path); // an email program that checks the link must not use it up
    const v = new Visitor();
    expect((await v.send(path, {})).where).toBe("/reset");
    expect(alertText((await new Visitor().send(path, {})).html)).toContain("already used");
    expect((await v.send("/reset", { password: GOOD, again: GOOD })).where).toBe("/signin?changed=1");
    expect((await new Visitor().signIn("new@example.com")).where).toBe("/shares");
  });

  test.each([
    ["short", "short", "10 characters"],
    ["aaaaaaaaaaaa", "aaaaaaaaaaaa", "different characters"],
    ["bilalshah1234", "bilalshah1234", "email name"],
    [GOOD, GOOD + "x", "different"],
    ["é1b2c".repeat(15), "é1b2c".repeat(15), "shorter"],
  ])("the weak password %s is refused", async (a, b, why) => {
    const v = new Visitor();
    await v.send("/forgot", { email: "bilal@example.com" });
    await v.send("/confirm?type=recovery&token_hash=reset-token-0123456789-bilal", {});
    const r = await v.send("/reset", { password: a, again: b });
    expect(alertText(r.html)).toContain(why);
    expect(fake.users[1]!.password).toBe(GOOD);
  });
});

describe("forgotten password", () => {
  const link = "/confirm?type=recovery&token_hash=reset-token-0123456789-ali";
  const NEW = "a brand new pass 7";

  test("changes the password and ends every session", async () => {
    const old = new Visitor();
    await old.signIn("ali@example.com");
    const v = new Visitor();
    await v.send("/forgot", { email: "ali@example.com" });
    expect((await v.send(link, {})).where).toBe("/reset");
    expect((await v.send("/reset", { password: NEW, again: NEW })).where).toBe("/signin?changed=1");
    expect((await old.go("/")).status).toBe(307);
    expect((await v.go("/")).status).toBe(307);
    expect((await new Visitor().signIn("ali@example.com")).where).toBeNull();
    expect((await new Visitor().signIn("ali@example.com", NEW)).where).toBe("/shares");
  });

  test("does not tell who has an account", async () => {
    const a = await new Visitor().send("/forgot", { email: "ali@example.com" });
    const b = await new Visitor().send("/forgot", { email: "nobody@example.com" });
    expect(statusText(a.html)).toBe(statusText(b.html));
    expect(statusText(a.html)).toContain("Check your email");
  });

  test("a stolen open session cannot change the password", async () => {
    const v = new Visitor();
    await v.signIn("ali@example.com");
    expect(await (await v.go("/reset")).text()).toContain("Ask for a new link");
    // Even with the form copied from someone who did open an email link.
    const other = new Visitor();
    await other.send("/forgot", { email: "bilal@example.com" });
    await other.send("/confirm?type=recovery&token_hash=reset-token-0123456789-bilal", {});
    const page = await (await other.go("/reset")).text();
    const r = await v.send("/reset", { password: NEW, again: NEW }, {}, 0, page);
    expect(alertText(r.html) + r.html).toContain("Ask for a new");
    expect(fake.users[0]!.password).toBe(GOOD);
  });

  test("made-up links and script in links do nothing", async () => {
    for (const q of ["type=recovery&token_hash=" + "x".repeat(40), "type=invite&token_hash=" + "x".repeat(40), 'type=recovery&token_hash="><script>alert(1)</script>']) {
      const v = new Visitor();
      const html = await (await v.go("/confirm?" + q)).text();
      expect(html).not.toContain("<script>alert(1)");
      const r = await v.send("/confirm?" + q, {});
      expect(r.where).toBeNull();
      expect(v.jar.size).toBe(0);
    }
  });
});

describe("the person's name", () => {
  test("is shown as text and never runs as code", async () => {
    const v = new Visitor();
    await v.signIn("ali@example.com");
    await v.send("/", { name: "<img src=x onerror=alert(1)>" }, {}, 1);
    expect(fake.users[0]!.name).toBe("<img src=x onerror=alert(1)>");
    expect(await (await v.go("/")).text()).not.toContain("<img src=x");
  });

  test("cannot be saved without signing in, and cannot be very long", async () => {
    const v = new Visitor();
    await v.signIn("ali@example.com");
    const r = await v.send("/", { name: "x".repeat(41) }, {}, 1);
    expect(alertText(r.html)).toContain("40 characters");
    expect(fake.users[0]!.name).toBe("");
  });
});

describe("links made by Supabase's own email text", () => {
  test("a new person gets in with the browser that asked, and only once", async () => {
    const v = new Visitor();
    await v.send("/signup", { email: "new@example.com" });
    expect((await v.go("/?code=code-new")).headers.get("location")).toBe("/open?code=code-new");
    expect((await new Visitor().go("/open?code=code-new")).headers.get("location")).toBe("/signin?old=1");
    expect((await v.go("/open?code=code-new")).headers.get("location")).toBe("/reset");
    expect((await v.go("/open?code=code-new")).headers.get("location")).toBe("/signin?old=1");
    expect((await v.send("/reset", { password: GOOD, again: GOOD })).where).toBe("/signin?changed=1");
    expect((await new Visitor().signIn("new@example.com")).where).toBe("/shares");
  });

  test("a forgotten password works the same way", async () => {
    const v = new Visitor();
    await v.send("/forgot", { email: "ali@example.com" });
    expect((await v.go("/open?code=code-ali")).headers.get("location")).toBe("/reset");
  });

  test("an old link says so", async () => {
    expect((await new Visitor().go("/?error=access_denied&error_code=otp_expired")).headers.get("location")).toBe("/signin?old=1");
    expect(await (await new Visitor().go("/signin?old=1")).text()).toContain("link is old");
  });
});

describe("the share pages", () => {
  const mine = [{ sym: "EFERT", q: 10, avg: 200.5, hi: 230, d: 3, p: "short" }];
  const save = (v: Visitor, body: unknown, headers: Record<string, string> = { origin: site }) =>
    v.go("/shares/mine", { method: "PUT", body: typeof body === "string" ? body : JSON.stringify(body), headers });

  test("are closed to visitors", async () => {
    const reply = await new Visitor().go("/shares");
    expect(reply.headers.get("location")).toBe("/signin");
    expect(await reply.text()).not.toContain("SHARE PAGES");
  });

  test("open after signing in, with a code on every script", async () => {
    const v = new Visitor();
    await v.signIn("ali@example.com");
    const reply = await v.go("/shares");
    const csp = reply.headers.get("content-security-policy")!;
    const code = /'nonce-([^']+)'/.exec(csp)![1]!;
    const html = await reply.text();
    expect(html).toContain("SHARE PAGES");
    expect(csp).toMatch(/script-src [^;]*nonce/);
    expect(/script-src [^;]*/.exec(csp)![0]).not.toContain("unsafe");
    for (const s of html.match(/<script[^>]*>/g)!) expect(s).toContain(`nonce="${code}"`);
    expect(reply.headers.get("cache-control")).toContain("no-store");
    expect(html).toContain('href="/">My account');
  });

  test("come from Supabase on a server without files, only for signed-in people", async () => {
    const page = readFileSync(PAGE);
    rmSync(PAGE);
    try {
      expect((await new Visitor().go("/shares")).headers.get("location")).toBe("/signin");
      const v = new Visitor();
      await v.signIn("ali@example.com");
      const html = await (await v.go("/shares")).text();
      expect(html).toContain("PAGE FROM SUPABASE");
      expect(html).toContain('<script nonce="');
    } finally {
      writeFileSync(PAGE, page);
    }
  });

  test("keep each person's shares apart", async () => {
    const [ali, bilal] = [new Visitor(), new Visitor()];
    await ali.signIn("ali@example.com");
    await bilal.signIn("bilal@example.com");
    expect((await save(ali, mine)).status).toBe(204);
    expect(fake.users[0]!.shares).toEqual(mine);
    expect(await (await ali.go("/shares")).text()).toContain('"EFERT"');
    expect(await (await bilal.go("/shares")).text()).not.toContain('"EFERT"');
    expect(fake.users[1]!.shares).toEqual([]);
  });

  test("save each person's own budget and refuse nonsense", async () => {
    const [ali, bilal] = [new Visitor(), new Visitor()];
    const put = (v: Visitor, body: unknown, headers: Record<string, string> = { origin: site }) =>
      v.go("/shares/plan", { method: "PUT", headers, body: typeof body === "string" ? body : JSON.stringify(body) });
    const plan = { budget: 30_000, sharia: true };
    expect((await put(ali, plan)).status).toBe(401);
    await ali.signIn("ali@example.com");
    await bilal.signIn("bilal@example.com");
    expect((await put(ali, plan, { origin: "https://evil.example" })).status).toBe(403);
    for (const bad of ["{", null, [], { budget: -1, sharia: true }, { budget: "5", sharia: true }, { budget: 1e10, sharia: true }, { budget: 5 }, " ".repeat(300)])
      expect((await put(ali, bad)).status, JSON.stringify(bad)).toBe(400);
    expect((await put(ali, { ...plan, more: "<b>" })).status).toBe(204);
    expect(fake.users[0]!.plan).toEqual(plan);
    expect(await (await ali.go("/shares")).text()).toContain('"budget":30000');
    expect(await (await bilal.go("/shares")).text()).not.toContain('"budget":30000');
  });

  test("give headlines only to signed-in people", async () => {
    // The visitor is refused before any news site is asked.
    const reply = await new Visitor().go("/shares/news");
    expect(reply.status).toBe(401);
    expect(await reply.text()).toBe("");
  });

  test("read the broker's emails only for the admin", async () => {
    const ask = (v: Visitor, headers: Record<string, string> = { origin: site }) => v.go("/shares/mail", { method: "POST", headers });
    const [ali, bilal] = [new Visitor(), new Visitor()];
    expect((await ask(ali)).status).toBe(401);
    await ali.signIn("ali@example.com");
    await bilal.signIn("bilal@example.com");
    expect((await ask(bilal)).status).toBe(403);
    expect((await ask(ali, { origin: "https://evil.example" })).status).toBe(403);
    expect((await ask(ali, {})).status).toBe(403);
    expect(await (await ask(ali)).json()).toEqual({ problem: "setup" });
    expect(await (await ali.go("/shares")).text()).toContain('"mail":true');
    expect(await (await bilal.go("/shares")).text()).toContain('"mail":false');
  });

  test("refuse saving for visitors, other websites and nonsense", async () => {
    expect((await save(new Visitor(), mine)).status).toBe(401);
    const v = new Visitor();
    await v.signIn("ali@example.com");
    expect((await save(v, mine, { origin: "https://evil.example" })).status).toBe(403);
    expect((await save(v, mine, {})).status).toBe(403);
    const one = mine[0]!;
    for (const bad of ["{", {}, [1], [{ ...one, sym: "</script>" }], [{ ...one, q: -1 }], [{ ...one, avg: "5" }], [{ ...one, p: "x" }], Array(101).fill(one), "x".repeat(30_000)])
      expect((await save(v, bad)).status, JSON.stringify(bad).slice(0, 40)).toBe(400);
    expect(fake.users[0]!.shares).toEqual([]);
  });
});
