import { existsSync, readFileSync } from "node:fs";
import { parseEnv } from "node:util";
import type { NextConfig } from "next";

// On your computer the settings are in the project's .env. Only these are taken from
// it: the website never needs, and never gets, the database password or the secret key.
// The last two stay on the server; they are for the admin's own portfolio.
const file = new URL("../.env", import.meta.url);
if (existsSync(file)) {
  const saved = parseEnv(readFileSync(file, "utf8"));
  for (const name of [
    "NEXT_PUBLIC_SUPABASE_URL", "NEXT_PUBLIC_SUPABASE_PUBLISHABLE_KEY",
    "ADMIN_EMAIL", "GMAIL_APP_PASSWORD",
  ])
    process.env[name] ??= saved[name];
}

const config: NextConfig = {
  distDir: process.env.NEXT_DIST || ".next",
  poweredByHeader: false,
  serverExternalPackages: ["imapflow", "unpdf"],
  reactStrictMode: true,
  turbopack: { root: import.meta.dirname },
  experimental: { serverActions: { bodySizeLimit: "20kb" } },
};
export default config;
