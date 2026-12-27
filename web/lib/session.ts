import "server-only";
import { cookies } from "next/headers";
import { client } from "./supabase";

export async function supabase() {
  const store = await cookies();
  return client(
    () => store.getAll(),
    (all) => {
      try {
        for (const c of all) store.set(c.name, c.value, c.options);
      } catch {
        // A page cannot set cookies while it is drawn; proxy.ts has already refreshed them.
      }
    },
  );
}

/** Asks Supabase, so a session that was ended elsewhere stops working at once. */
export async function currentUser() {
  const db = await supabase();
  const { data } = await db.auth.getUser();
  return { db, user: data.user };
}

/** True for 15 minutes after opening a link from an email. */
export async function cameFromEmail() {
  const db = await supabase();
  const { data } = await db.auth.getClaims();
  const steps = (data?.claims.amr ?? []) as { method?: string; timestamp?: number }[];
  const now = Date.now() / 1000;
  return steps.some((s) => s?.method !== "password" && now - (s?.timestamp ?? 0) < 900);
}
