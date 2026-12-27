import { latestNews } from "../../../lib/news";
import { priceStatus } from "../../../lib/prices";
import { currentUser } from "../../../lib/session";

/** Fresh headlines, and how the last price update went. Only signed-in people can ask. */
export async function GET() {
  const { db, user } = await currentUser();
  if (!user) return new Response(null, { status: 401 });
  return Response.json({ ...(await latestNews()), prices: await priceStatus(db) }, { headers: { "Cache-Control": "private, no-store" } });
}
