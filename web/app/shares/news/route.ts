import { latestNews } from "../../../lib/news";
import { currentUser } from "../../../lib/session";

/** Fresh headlines for the News page. Only signed-in people can ask. */
export async function GET() {
  const { user } = await currentUser();
  if (!user) return new Response(null, { status: 401 });
  return Response.json(await latestNews(), { headers: { "Cache-Control": "private, no-store" } });
}
