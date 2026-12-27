import { redirect } from "next/navigation";
import { currentUser } from "../lib/session";
import { saveName, signOut } from "./actions";
import { Form } from "./form";
import { Logo } from "./logo";

type Props = { searchParams: Promise<Record<string, string | string[] | undefined>> };

export default async function Home({ searchParams }: Props) {
  // Links in Supabase's own emails come back to this page.
  const { code, error, empty } = await searchParams;
  if (typeof code === "string") redirect(`/open?code=${encodeURIComponent(code)}`);
  if (error) redirect("/signin?old=1");
  const { db, user } = await currentUser();
  if (!user) redirect("/signin");
  const { data } = await db.from("profiles").select("display_name").eq("id", user.id).maybeSingle();
  const name = data?.display_name ?? "";
  return (
    <main className="home">
      <header>
        <Logo />
        <form action={signOut}>
          <button className="link">Sign out</button>
        </form>
      </header>
      <h1>{name ? `Welcome, ${name}` : "Welcome"}</h1>
      <p className="sub">
        You are signed in as <b>{user.email}</b>.{" "}
        {empty ? "The share pages are not ready yet. They come with the next price update." : ""}
      </p>
      <p>
        <a href="/shares">Open the share pages</a>
      </p>
      <Form action={saveName} button="Save name" done={<p className="done">Saved.</p>}>
        <label>
          Your name
          <input name="name" defaultValue={name} maxLength={40} autoComplete="given-name" />
        </label>
      </Form>
    </main>
  );
}
