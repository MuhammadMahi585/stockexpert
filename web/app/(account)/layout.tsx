import type { ReactNode } from "react";
import { Logo } from "../logo";

export default function AccountLayout({ children }: { children: ReactNode }) {
  return (
    <main className="login">
      <section className="pitch">
        <Logo />
        <div>
          <p className="lh">Know what to buy, when to sell and when to wait.</p>
          <p>Your private plan for the Pakistan Stock Exchange.</p>
        </div>
      </section>
      <section className="panel">
        <div className="lf">{children}</div>
      </section>
    </main>
  );
}
