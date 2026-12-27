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

/** True only for the one address in ADMIN_EMAIL. Supabase has checked that the person owns it. */
export function isAdmin(address: string | undefined): boolean {
  const admin = (process.env.ADMIN_EMAIL ?? "").trim().toLowerCase();
  return admin !== "" && address?.toLowerCase() === admin;
}

/** True when the request comes from a page of this website. */
export function sameSite(request: Request): boolean {
  const origin = request.headers.get("origin");
  return !!origin && URL.canParse(origin) && new URL(origin).host === request.headers.get("host");
}

/** The person's shares, or null when anything about them is not as expected. */
export function cleanShares(raw: string) {
  if (raw.length > 15_000) return null;
  let list: unknown;
  try {
    list = JSON.parse(raw);
  } catch {
    return null;
  }
  if (!Array.isArray(list) || list.length > 100) return null;
  const number = (v: unknown) => typeof v === "number" && v >= 0 && v <= 1e9;
  const clean = [];
  for (const o of list) {
    if (typeof o !== "object" || o === null) return null;
    const { sym, q, avg, hi, d, p, on } = o as Record<string, unknown>;
    if (typeof sym !== "string" || !/^[A-Z0-9]{1,12}$/.test(sym)) return null;
    if (![q, avg, hi, d].every(number) || (p !== "short" && p !== "long" && p !== "")) return null;
    if (on !== undefined && (typeof on !== "string" || !/^\d{4}-\d\d-\d\d$/.test(on))) return null;
    // An empty plan means the person has not chosen one yet.
    clean.push({ sym, q, avg, hi, d, p, ...(on ? { on } : {}) }); // `on`: the price date it was saved with
  }
  return clean;
}

/** The budget of the 3-month plan, or null when it is not as expected. */
export function cleanPlan(raw: string) {
  if (raw.length > 200) return null;
  let plan: unknown;
  try {
    plan = JSON.parse(raw);
  } catch {
    return null;
  }
  const { budget, sharia, s } = (plan ?? {}) as Record<string, unknown>;
  if (typeof budget !== "number" || !(budget >= 0 && budget <= 1e9) || typeof sharia !== "boolean") return null;
  // `s`: the shares in the plan, so that their prices are updated first.
  if (s !== undefined && !(Array.isArray(s) && s.length <= 5 && s.every((x) => typeof x === "string" && /^[A-Z0-9]{1,12}$/.test(x)))) return null;
  return { budget, sharia, ...(s ? { s: s as string[] } : {}) };
}
