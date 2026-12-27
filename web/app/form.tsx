"use client";

import { type ReactNode, useActionState, useState } from "react";
import type { State } from "./actions";

type Action = (state: State, form: FormData) => Promise<State>;

export function Form(props: {
  action: Action;
  button: string;
  children?: ReactNode;
  done?: ReactNode;
}) {
  const [state, act, busy] = useActionState(props.action, {});
  if (state.sent && props.done) return <div role="status">{props.done}</div>;
  return (
    <form action={act} className="lf">
      {props.children}
      <p className="lerr" role="alert">
        {state.error}
      </p>
      <button className="primary" disabled={busy}>
        {busy ? "Please wait" : props.button}
      </button>
    </form>
  );
}

export function Password(props: { name: string; label: string; isNew?: boolean }) {
  const [shown, show] = useState(false);
  return (
    <label>
      {props.label}
      <span className="pw">
        <input
          name={props.name}
          type={shown ? "text" : "password"}
          autoComplete={props.isNew ? "new-password" : "current-password"}
          maxLength={200}
          required
        />
        <button
          type="button"
          aria-pressed={shown}
          aria-label={`Show: ${props.label}`}
          onClick={() => show(!shown)}
        >
          {shown ? "Hide" : "Show"}
        </button>
      </span>
    </label>
  );
}

export function Email() {
  return (
    <label>
      Email
      <input name="email" type="email" autoComplete="username" maxLength={254} required />
    </label>
  );
}
