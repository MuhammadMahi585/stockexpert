import type { NextRequest } from "next/server";
import { isAdmin, sameSite } from "../../../lib/checks";
import { sharesFromMail } from "../../../lib/mailbox";
import { currentUser } from "../../../lib/session";

/** The admin's own shares, from the broker's emails. Nobody else can ask for them. */
export async function POST(request: NextRequest) {
  if (!sameSite(request)) return new Response(null, { status: 403 });
  const { user } = await currentUser();
  if (!user) return new Response(null, { status: 401 });
  if (!isAdmin(user.email)) return new Response(null, { status: 403 });
  const pass = (process.env.GMAIL_APP_PASSWORD ?? "").replaceAll(" ", "");
  if (!pass) return Response.json({ problem: "setup" });
  try {
    return Response.json(await sharesFromMail(user.email!, pass));
  } catch (e) {
    const refused = (e as { authenticationFailed?: boolean }).authenticationFailed;
    return Response.json({ problem: refused ? "password" : "mail" });
  }
}
