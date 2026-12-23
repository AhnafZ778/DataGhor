"use client";
// Owner: Anik Rahman

import { useRouter } from "next/navigation";
import { useState, type FormEvent } from "react";

import { request } from "@/components/api";
import { Feedback, Field, Panel, useAction } from "@/components/feature";
import { type Actor, useSession } from "@/components/session";

type Challenge = { challenge: string; delivery: string; demo_code?: string };
type AccountMode = "sign in" | "customer" | "company";

const accountModes: { value: AccountMode; label: string }[] = [
  { value: "sign in", label: "Sign in" },
  { value: "customer", label: "Register as a customer" },
  { value: "company", label: "Register a company" },
];

const destinations = {
  customer: "/catalog-consent", company_developer: "/secure-access",
  compliance_officer: "/catalog-consent", system_admin: "/secure-access",
  partner_vendor: "/partner-corrections",
};

export default function SignIn() {
  const [mode, setMode] = useState<AccountMode>("sign in");
  const [challenge, setChallenge] = useState<Challenge>();
  const action = useAction();
  const { setActor, demoEnabled } = useSession();
  const router = useRouter();

  function submit(event: FormEvent<HTMLFormElement>) {
    event.preventDefault();
    const form = Object.fromEntries(new FormData(event.currentTarget));
    void action.run(async () => {
      if (challenge) {
        const actor = await request<Actor>("/session/verify", {
          method: "POST", body: JSON.stringify({ challenge: challenge.challenge, code: form.code }),
        });
        setActor(actor);
        router.push(destinations[actor.role]);
      } else if (mode === "sign in") {
        setChallenge(await request<Challenge>("/session/login", { method: "POST", body: JSON.stringify(form) }));
      } else {
        await request("/session/register", { method: "POST", body: JSON.stringify({ ...form, kind: mode }) });
        setMode("sign in");
      }
    }, mode !== "sign in" ? "Registered. Sign in with your username." : "");
  }

  return <>
    <header className="page-heading"><h1>DataGhor account</h1></header>
    <Panel title={challenge ? "Enter your verification code" : mode === "sign in" ? "Sign in" : "Register"}>
      {!challenge && <div className="row-actions" aria-label="Account action">
        {accountModes.filter(({ value }) => value !== "customer" || demoEnabled).map(({ value, label }) => <button key={value} type="button" aria-pressed={mode === value}
          className="data-button account-mode" onClick={() => setMode(value)}>
          {label}
        </button>)}
      </div>}
      <Feedback {...action} />
      <form className="data-form" onSubmit={submit} key={challenge?.challenge ?? mode}>
        {challenge ? <>
          {challenge.demo_code && <p className="alert">Local demo code <strong>{challenge.demo_code}</strong></p>}
          {!challenge.demo_code && <p>Check your email for the code.</p>}
          <Field label="Verification code"><input name="code" autoComplete="one-time-code" inputMode="numeric" pattern="[0-9]{6}" required /></Field>
          <div className="row-actions">
            <button className="data-button" disabled={action.busy}>Verify and sign in</button>
            <button className="data-button secondary" type="button" onClick={() => setChallenge(undefined)}>Get a new code</button>
          </div>
        </> : <>
          {mode !== "sign in" && <>
            <Field label={mode === "company" ? "Company name" : "Full name"}><input name="name" required minLength={2} maxLength={120} /></Field>
            <Field label="Mobile number"><input name="phone" type="tel" placeholder="+8801700000042" autoComplete="tel" required /></Field>
            <Field label="Email"><input name="email" type="email" autoComplete="email" required /></Field>
          </>}
          <Field label="Username"><input name="username" autoComplete="username" autoCapitalize="none"
            spellCheck={false} maxLength={64} pattern="[a-zA-Z0-9._\-]+"
            title="Use letters, numbers, dots, underscores or hyphens." required /></Field>
          <Field label="Password"><input name="password" type="password" minLength={10} maxLength={128} autoComplete={mode === "sign in" ? "current-password" : "new-password"} required /></Field>
          {mode === "customer" && <Field label="NID number"><input name="nid" inputMode="numeric" pattern="[0-9]{10}|[0-9]{13}|[0-9]{17}" required /></Field>}
          {mode === "company" && <>
            <Field label="Trade license number"><input name="trade_license" minLength={3} required /></Field>
            <Field label="TIN or BIN"><input name="registration_number" minLength={3} required /></Field>
          </>}
          <div className="form-actions"><button className="data-button" disabled={action.busy}>{mode === "sign in" ? "Continue to verification" : "Register"}</button></div>
        </>}
      </form>
    </Panel>
  </>;
}
