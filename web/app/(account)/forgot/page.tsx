import Link from "next/link";
import { forgot } from "../../actions";
import { Email, Form } from "../../form";

export default function Forgot() {
  return (
    <>
      <h1>Reset your password</h1>
      <p className="sub">We will email you a link to choose a new password.</p>
      <Form
        action={forgot}
        button="Send the link"
        done={
          <p className="done">
            Check your email. If this address has an account, a link is on its way. It works for one
            hour.
          </p>
        }
      >
        <Email />
      </Form>
      <Link href="/signin">Back to sign in</Link>
    </>
  );
}
