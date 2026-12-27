"use server";

import { redirect } from "next/navigation";
import { email, linkType, passwordProblem, text } from "../lib/checks";
import { cameFromEmail, currentUser, supabase } from "../lib/session";

export type State = { error?: string; sent?: boolean };

const TRY_LATER = "That did not work. Wait a few minutes and try again.";
const ADDRESS = "Enter your email address, such as you@example.com.";

export async function signIn(_: State, form: FormData): Promise<State> {
  const address = email(form);
  const password = text(form, "password");
  if (!address || !password || password.length > 200)
    return { error: "The email or password is wrong." };
  const db = await supabase();
  const { error } = await db.auth.signInWithPassword({ email: address, password });
  if (error?.status === 429) return { error: "Too many tries. Wait a few minutes." };
  if (error && (error.status ?? 500) >= 500) return { error: TRY_LATER };
  if (error) return { error: "The email or password is wrong." };
  redirect("/shares");
}

export async function signUp(_: State, form: FormData): Promise<State> {
  const address = email(form);
  if (!address) return { error: ADDRESS };
  const db = await supabase();
  // The person chooses the real password after opening the link. This random one is never shown,
  // so nobody can set a password for an address that is not theirs.
  const random = crypto.randomUUID() + crypto.randomUUID().slice(0, 20);
  const { error } = await db.auth.signUp({ email: address, password: random });
  if (error?.status === 429) return { error: "Too many tries. Wait a few minutes." };
  // The answer is the same for every address, so nobody can find out who has an account.
  if (error) console.error("sign-up refused:", error.code ?? error.status);
  return { sent: true };
}

export async function forgot(_: State, form: FormData): Promise<State> {
  const address = email(form);
  if (!address) return { error: ADDRESS };
  const db = await supabase();
  const { error } = await db.auth.resetPasswordForEmail(address);
  if (error) console.error("reset email not sent:", error.code ?? error.status);
  return { sent: true };
}

/** A button and not the link itself, because some email programs open every link to check it. */
export async function openLink(_: State, form: FormData): Promise<State> {
  const type = linkType(form.get("type"));
  const token = text(form, "token_hash");
  const old = { error: "This link is old or was already used. Ask for a new one." };
  if (!type || !/^[\w-]{20,200}$/.test(token)) return old;
  const db = await supabase();
  const { error } = await db.auth.verifyOtp({ type, token_hash: token });
  if (error) return old;
  redirect("/reset");
}

export async function reset(_: State, form: FormData): Promise<State> {
  const { db, user } = await currentUser();
  if (!user || !(await cameFromEmail()))
    return { error: "This link is old. Ask for a new one." };
  const problem = passwordProblem(form, user.email);
  if (problem) return { error: problem };
  const { error } = await db.auth.updateUser({ password: text(form, "password") });
  if (error?.code === "same_password") return { error: "This is your old password. Choose another." };
  if (error) return { error: TRY_LATER };
  await db.auth.signOut({ scope: "global" });
  redirect("/signin?changed=1");
}

export async function saveName(_: State, form: FormData): Promise<State> {
  const { db, user } = await currentUser();
  if (!user) redirect("/signin");
  const name = text(form, "name").trim();
  if (name.length > 40) return { error: "Use at most 40 characters." };
  const { error } = await db.from("profiles").update({ display_name: name }).eq("id", user.id);
  return error ? { error: TRY_LATER } : { sent: true };
}

export async function signOut() {
  const { db } = await currentUser();
  await db.auth.signOut({ scope: "local" });
  redirect("/signin");
}
