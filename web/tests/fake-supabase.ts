import { createHash, createHmac, randomUUID } from "node:crypto";
import { createServer } from "node:http";
import type { AddressInfo } from "node:net";

type User = { id: string; email: string; password: string; confirmed: boolean; name: string; shares: unknown[]; plan: unknown };

/** Answers like Supabase, in memory, so tests never touch real accounts or send emails. */
export async function fakeSupabase() {
  const users: User[] = [];
  const invited = new Set<string>();
  const sessions = new Map<string, string>();
  const links = new Map<string, { email: string; type: string }>();
  const codes = new Map<string, { user: User; challenge: string }>();
  const calls: string[] = [];
  const b64 = (v: unknown) => Buffer.from(JSON.stringify(v)).toString("base64url");
  const sign = (body: string) => createHmac("sha256", "test").update(body).digest("base64url");
  const shown = (u: User) => ({ id: u.id, email: u.email, aud: "authenticated", app_metadata: {}, user_metadata: {}, created_at: "2026-01-01T00:00:00Z" });

  function session(u: User, method: string, age = 0) {
    const id = randomUUID();
    sessions.set(id, u.id);
    const now = Math.floor(Date.now() / 1000);
    const body = `${b64({ alg: "HS256", typ: "JWT" })}.${b64({
      sub: u.id, email: u.email, role: "authenticated", session_id: id, exp: now + 3600, iat: now,
      amr: [{ method, timestamp: now - age }],
    })}`;
    return { access_token: `${body}.${sign(body)}`, refresh_token: randomUUID(), token_type: "bearer", expires_in: 3600, expires_at: now + 3600, user: shown(u) };
  }
  function who(header = "") {
    const [h, p, s] = header.replace("Bearer ", "").split(".");
    if (!p || sign(`${h}.${p}`) !== s) return;
    const claims = JSON.parse(Buffer.from(p, "base64url").toString());
    if (!sessions.has(claims.session_id)) return;
    return { user: users.find((u) => u.id === claims.sub)!, session: claims.session_id as string };
  }

  const server = createServer(async (req, res) => {
    let raw = "";
    for await (const part of req) raw += part;
    const url = new URL(req.url!, "http://x");
    const body = raw ? JSON.parse(raw) : {};
    const reply = (status: number, data?: unknown) => {
      res.writeHead(status, { "content-type": "application/json" });
      res.end(data === undefined ? "" : JSON.stringify(data));
    };
    calls.push(`${req.method} ${url.pathname}`);
    const me = who(req.headers.authorization);
    const found = users.find((u) => u.email === body.email);
    switch (`${req.method} ${url.pathname}`) {
      case "GET /auth/v1/.well-known/jwks.json":
        return reply(200, { keys: [] });
      case "POST /auth/v1/token": {
        if (url.searchParams.get("grant_type") === "pkce") {
          const code = codes.get(body.auth_code);
          const proof = createHash("sha256").update(String(body.code_verifier)).digest("base64url");
          if (!code || code.challenge !== proof) return reply(400, { code: "bad_code_verifier", message: "no" });
          codes.delete(body.auth_code);
          code.user.confirmed = true;
          return reply(200, session(code.user, "otp"));
        }
        if (!found || found.password !== body.password)
          return reply(400, { code: "invalid_credentials", message: "Invalid login credentials" });
        if (!found.confirmed) return reply(400, { code: "email_not_confirmed", message: "Email not confirmed" });
        return reply(200, session(found, "password"));
      }
      case "POST /auth/v1/signup": {
        if (!invited.has(body.email)) return reply(500, { code: "unexpected_failure", message: "Database error saving new user" });
        const u = found ?? { id: randomUUID(), email: body.email, password: body.password, confirmed: false, name: "", shares: [], plan: {} };
        if (!found) {
          users.push(u);
          links.set("signup-token-0123456789-" + u.email.split("@")[0], { email: u.email, type: "email" });
        }
        if (!found && body.code_challenge) codes.set("code-" + u.email.split("@")[0], { user: u, challenge: body.code_challenge });
        return reply(200, shown(u));
      }
      case "POST /auth/v1/recover":
        if (found) links.set("reset-token-0123456789-" + found.email.split("@")[0], { email: found.email, type: "recovery" });
        if (found && body.code_challenge) codes.set("code-" + found.email.split("@")[0], { user: found, challenge: body.code_challenge });
        return reply(200, {});
      case "POST /auth/v1/verify": {
        const link = links.get(body.token_hash);
        if (!link || link.type !== body.type) return reply(403, { code: "otp_expired", message: "expired" });
        links.delete(body.token_hash);
        const u = users.find((x) => x.email === link.email)!;
        u.confirmed = true;
        return reply(200, session(u, "otp"));
      }
      case "GET /auth/v1/user":
        return me ? reply(200, shown(me.user)) : reply(403, { code: "session_not_found", message: "no" });
      case "PUT /auth/v1/user":
        if (!me) return reply(403, { code: "session_not_found", message: "no" });
        me.user.password = body.password;
        return reply(200, shown(me.user));
      case "POST /auth/v1/logout":
        if (!me) return reply(403, { code: "session_not_found", message: "no" });
        for (const [s, id] of sessions) if (id === me.user.id && (url.searchParams.get("scope") === "global" || s === me.session)) sessions.delete(s);
        return reply(204);
      case "GET /rest/v1/profiles":
        return me ? reply(200, [{ display_name: me.user.name, shares: me.user.shares, buying_plan: me.user.plan }]) : reply(401, {});
      case "GET /rest/v1/share_page":
        return me ? reply(200, [{ html: "<script>1</script>PAGE FROM SUPABASE", built_at: "2026-12-29T15:00:00Z", status: {} }]) : reply(401, {});
      case "PATCH /rest/v1/profiles":
        if (!me) return reply(401, {});
        if ("display_name" in body) me.user.name = body.display_name;
        if ("shares" in body) me.user.shares = body.shares;
        if ("buying_plan" in body) me.user.plan = body.buying_plan;
        return reply(204);
    }
    reply(404, {});
  });
  await new Promise<void>((done) => server.listen(0, "127.0.0.1", done));
  return {
    url: `http://127.0.0.1:${(server.address() as AddressInfo).port}`,
    users, invited, calls, session,
    close: () => server.close(),
  };
}
