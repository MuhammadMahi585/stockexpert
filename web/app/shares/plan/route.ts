import type { NextRequest } from "next/server";
import { cleanPlan, sameSite } from "../../../lib/checks";
import { watch } from "../../../lib/prices";
import { currentUser } from "../../../lib/session";

/** Saves the person's own budget for the 3-month plan. The database allows changing only one's own row. */
export async function PUT(request: NextRequest) {
  const answer = (status: number) => new Response(null, { status });
  if (!sameSite(request)) return answer(403);
  const { db, user } = await currentUser();
  if (!user) return answer(401);
  const buying_plan = cleanPlan(await request.text());
  if (!buying_plan) return answer(400);
  const { error } = await db.from("profiles").update({ buying_plan }).eq("id", user.id);
  if (!error) void watch(buying_plan.s ?? []);
  return answer(error ? 500 : 204);
}
