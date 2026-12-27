export const SHORTEST = 10;
export const LONGEST = 72; // Supabase ignores anything after 72 bytes

export function text(form: FormData, name: string): string {
  const value = form.get(name);
  return typeof value === "string" ? value : "";
}

export function email(form: FormData): string | null {
  const value = text(form, "email").trim().toLowerCase();
  return value.length <= 254 && /^[^\s@<>"]+@[^\s@<>"]+\.[^\s@<>"]+$/.test(value) ? value : null;
}

/** What is wrong with a new password, or null. */
export function passwordProblem(form: FormData, address = ""): string | null {
  const value = text(form, "password");
  if (value.length < SHORTEST) return `Use at least ${SHORTEST} characters.`;
  if (new TextEncoder().encode(value).length > LONGEST) return "Use a shorter password.";
  if (new Set(value).size < 5) return "Use more different characters.";
  const name = address.split("@")[0] ?? "";
  if (name.length > 3 && value.toLowerCase().includes(name))
    return "Do not use your email name in the password.";
  if (value !== text(form, "again")) return "The two passwords are different.";
  return null;
}

/** Only the two kinds of link this website sends. */
export function linkType(value: unknown): "email" | "recovery" | null {
  return value === "email" || value === "recovery" ? value : null;
}
