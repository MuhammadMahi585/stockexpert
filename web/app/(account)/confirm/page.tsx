import Link from "next/link";
import { linkType } from "../../../lib/checks";
import { openLink } from "../../actions";
import { Form } from "../../form";

type Props = { searchParams: Promise<Record<string, string | string[] | undefined>> };

export default async function Confirm({ searchParams }: Props) {
  const { token_hash, type } = await searchParams;
  const kind = linkType(type);
  const usable = kind && typeof token_hash === "string";
  return (
    <>
      <h1>{kind === "recovery" ? "Reset your password" : "Finish your account"}</h1>
      {usable ? (
        <Form action={openLink} button="Continue">
          <input type="hidden" name="type" value={kind} />
          <input type="hidden" name="token_hash" value={token_hash} />
        </Form>
      ) : (
        <p className="sub">This link is not complete. Open it again from your email.</p>
      )}
      <Link href="/signin">Back to sign in</Link>
    </>
  );
}
