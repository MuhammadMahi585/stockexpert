import { type CookieOptions, createServerClient } from "@supabase/ssr";

type Cookie = { name: string; value: string; options: CookieOptions };

/** Sign-in cookies are out of reach for scripts and are not sent from other websites. */
export function client(
  getAll: () => { name: string; value: string }[],
  setAll: (cookies: Cookie[]) => void,
) {
  const url = process.env.NEXT_PUBLIC_SUPABASE_URL;
  const key = process.env.NEXT_PUBLIC_SUPABASE_PUBLISHABLE_KEY;
  if (!url || !key) throw new Error("The Supabase address or public key is missing");
  return createServerClient(url, key, {
    cookies: {
      getAll,
      setAll: (cookies) =>
        setAll(
          cookies.map(({ name, value, options }) => ({
            name,
            value,
            options: {
              ...options,
              httpOnly: true,
              sameSite: "lax",
              path: "/",
              secure: process.env.NODE_ENV === "production",
            },
          })),
        ),
    },
  });
}
