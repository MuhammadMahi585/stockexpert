import { type NextRequest, NextResponse } from "next/server";
import { securityHeaders } from "./lib/security";
import { client } from "./lib/supabase";

/** Runs before every page: refreshes the sign-in and adds the security rules. */
export async function proxy(request: NextRequest) {
  const nonce = btoa(crypto.randomUUID());
  const rules = securityHeaders(
    nonce,
    process.env.NODE_ENV === "development",
    request.nextUrl.pathname === "/shares",
  );
  const pass = () => {
    const headers = new Headers(request.headers);
    headers.set("Content-Security-Policy", rules["Content-Security-Policy"]!);
    return NextResponse.next({ request: { headers } });
  };
  let response = pass();
  if (request.cookies.getAll().some((c) => c.name.startsWith("sb-"))) {
    const db = client(
      () => request.cookies.getAll(),
      (all) => {
        for (const c of all) request.cookies.set(c.name, c.value);
        response = pass();
        for (const c of all) response.cookies.set(c.name, c.value, c.options);
      },
    );
    await db.auth.getClaims();
  }
  for (const [name, value] of Object.entries(rules)) response.headers.set(name, value);
  return response;
}

export const config = { matcher: ["/((?!_next/static|_next/image).*)"] };
