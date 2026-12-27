import { readFile } from "node:fs/promises";
import { join } from "node:path";
import type { NextRequest } from "next/server";
import { isAdmin } from "../../lib/checks";
import { watch } from "../../lib/prices";
import { currentUser } from "../../lib/session";

/** The share pages, built by tools/make-preview.py. Only signed-in people can open them. */
export async function GET(request: NextRequest) {
  const { db, user } = await currentUser();
  if (!user) return new Response(null, { status: 303, headers: { Location: "/signin" } });
  const file = process.env.SHARES_PAGE || join(process.cwd(), "..", "data", "preview.html");
  const page = await readFile(/* turbopackIgnore: true */ file, "utf8").catch(() => null);
  if (page === null) return new Response(null, { status: 303, headers: { Location: "/?empty=1" } });
  const { data } = await db.from("profiles").select("shares, buying_plan").eq("id", user.id).maybeSingle();
  const known = (list: unknown) => (Array.isArray(list) ? list : []);
  void watch([...known(data?.shares).map((o) => String(o?.sym)), ...known(data?.buying_plan?.s).map(String)]);
  const nonce = /'nonce-([^']+)'/.exec(request.headers.get("content-security-policy") ?? "")?.[1];
  const own = JSON.stringify({ id: user.id, shares: data?.shares ?? [], plan: data?.buying_plan ?? {}, mail: isAdmin(user.email) }).replaceAll("<", "\\u003c");
  const html = page
    .replaceAll("<script>", `<script nonce="${nonce}">`)
    .replace("<script", () => `<script nonce="${nonce}">window.ACCOUNT=${own}</script><script`)
    .replaceAll('href="#signin">Sign out', 'href="/">My account');
  return new Response(html, { headers: { "Content-Type": "text/html; charset=utf-8" } });
}
