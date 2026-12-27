import Link from "next/link";
import { signUp } from "../../actions";
import { Email, Form } from "../../form";

export default function SignUp() {
  return (
    <>
      <h1>Create your account</h1>
      <p className="sub">This website is private. Use the email address that was invited. You choose your password after opening the link we email you.</p>
      <Form
        action={signUp}
        button="Create account"
        done={
          <p className="done">
            Check your email. If your address is invited, a link to finish your account is on its
            way. Nothing after 10 minutes? Look in spam, or ask the owner to invite you.
          </p>
        }
      >
        <Email />
      </Form>
      <Link href="/signin">I already have an account</Link>
    </>
  );
}
