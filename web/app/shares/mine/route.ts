import type { NextRequest } from "next/server";
import { cleanShares, sameSite } from "../../../lib/checks";
import { watch } from "../../../lib/prices";
import { currentUser } from "../../../lib/session";

/** Saves the person's own shares. The database allows changing only one's own row. */
export async function PUT(request: NextRequest) {
  const answer = (status: number) => new Response(null, { status });
  if (!sameSite(request)) return answer(403);
  const { db, user } = await currentUser();
  if (!user) return answer(401);
  const shares = cleanShares(await request.text());
  if (!shares) return answer(400);
  const { error } = await db.from("profiles").update({ shares }).eq("id", user.id);
  if (!error) void watch(shares.map((o) => String(o.sym)));
  return answer(error ? 500 : 204);
}
