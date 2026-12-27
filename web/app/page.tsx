import { redirect } from "next/navigation";
import { currentUser } from "../lib/session";
import { saveName, signOut } from "./actions";
import { Form } from "./form";
import { Logo } from "./logo";

export default async function Home() {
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
        You are signed in as <b>{user.email}</b>. The share pages will be added here next.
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
