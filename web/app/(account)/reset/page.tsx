import Link from "next/link";
import { cameFromEmail, currentUser } from "../../../lib/session";
import { reset } from "../../actions";
import { Form, Password } from "../../form";

export default async function Reset() {
  const allowed = (await currentUser()).user && (await cameFromEmail());
  if (!allowed)
    return (
      <>
        <h1>Ask for a new link</h1>
        <p className="sub">A password can only be changed with a fresh link from your email.</p>
        <Link href="/forgot">Send me a link</Link>
        <Link href="/signin">Back to sign in</Link>
      </>
    );
  return (
    <>
      <h1>Choose your password</h1>
      <p className="sub">After saving, sign in with it. Any other device is signed out.</p>
      <Form action={reset} button="Save new password">
        <Password name="password" label="New password, at least 10 characters" isNew />
        <Password name="again" label="Type the password again" isNew />
      </Form>
    </>
  );
}
