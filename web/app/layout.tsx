import type { Metadata } from "next";
import { connection } from "next/server";
import type { ReactNode } from "react";
import "./globals.css";

export const metadata: Metadata = {
  title: "StockExpert",
  description: "A private plan for the Pakistan Stock Exchange",
  robots: { index: false, follow: false },
};

export default async function Layout({ children }: { children: ReactNode }) {
  await connection(); // every page is made for one visit, with its own security code
  return (
    <html lang="en">
      <body>{children}</body>
    </html>
  );
}
