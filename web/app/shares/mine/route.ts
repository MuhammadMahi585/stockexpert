import type { NextRequest } from "next/server";
import { cleanShares } from "../../../lib/checks";
import { currentUser } from "../../../lib/session";

/** Saves the person's own shares. The database allows changing only one's own row. */
export async function PUT(request: NextRequest) {
  const answer = (status: number) => new Response(null, { status });
  const origin = request.headers.get("origin");
  if (!origin || !URL.canParse(origin) || new URL(origin).host !== request.headers.get("host"))
    return answer(403);
  const { db, user } = await currentUser();
  if (!user) return answer(401);
  const shares = cleanShares(await request.text());
  if (!shares) return answer(400);
  const { error } = await db.from("profiles").update({ shares }).eq("id", user.id);
  return answer(error ? 500 : 204);
}
