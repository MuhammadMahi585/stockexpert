import Link from "next/link";
import { redirect } from "next/navigation";
import { currentUser } from "../../../lib/session";
import { signIn } from "../../actions";
import { Email, Form, Password } from "../../form";

type Props = { searchParams: Promise<Record<string, string | string[] | undefined>> };

export default async function SignIn({ searchParams }: Props) {
  if ((await currentUser()).user) redirect("/shares");
  const { changed, old } = await searchParams;
  return (
    <>
      <h1>Sign in</h1>
      <p className="sub">Each person has their own account.</p>
      {changed === "1" && (
        <p className="done" role="status">
          Your password is saved. Sign in with it.
        </p>
      )}
      {old === "1" && (
        <p className="done" role="status">
          That link is old, was already used, or was opened in another browser. Ask for a new one with
          “Forgot your password?”.
        </p>
      )}
      <Form action={signIn} button="Sign in">
        <Email />
        <Password name="password" label="Password" />
      </Form>
      <Link href="/forgot">Forgot your password?</Link>
      <Link href="/signup">Create your account</Link>
    </>
  );
}
