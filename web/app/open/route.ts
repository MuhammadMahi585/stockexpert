import type { NextRequest } from "next/server";
import { supabase } from "../../lib/session";

/** Opens the link in Supabase's own emails. It works only in the browser that asked for it. */
export async function GET(request: NextRequest) {
  const code = request.nextUrl.searchParams.get("code") ?? "";
  const go = (to: string) => new Response(null, { status: 303, headers: { Location: to } });
  if (!/^[\w-]{4,200}$/.test(code)) return go("/signin?old=1");
  const { error } = await (await supabase()).auth.exchangeCodeForSession(code);
  return go(error ? "/signin?old=1" : "/reset");
}
