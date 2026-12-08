"use client";

import Link from "next/link";
import { useState, type FormEvent } from "react";

import { request } from "@/components/api";
import { Empty, Feedback, Field, Panel, PurposeOptions, useAction, useRead } from "@/components/feature";
import { useSession } from "@/components/session";

const base = "/secure-access";
type RecordRow = { id: string; name: string; subject_id: string; masked: string[] };

function Vault() {
  const result = useRead<RecordRow[]>(base + "/vault", true);
  const action = useAction(result.reload);
  const [token, setToken] = useState("");
  function submit(event: FormEvent<HTMLFormElement>) {
    event.preventDefault();
    const form = event.currentTarget;
    const { record, ...body } = Object.fromEntries(new FormData(form));
    void action.run(async () => {
      const result = await request<{ token: string }>(base + "/vault/" + record,
        { method: "POST", body: JSON.stringify(body) });
      setToken(result.token);
      form.reset();
    }, "Value protected and Dhaka sync queued.");
  }
  return <Panel title="Sensitive data vault">
    <Feedback error={result.error} loading={result.loading} />
    <Feedback {...action} />
    {result.data?.length === 0 && <Empty>Create a linked record in Storage & retention to tokenize one of its fields.</Empty>}
    {result.data && result.data.length > 0 && <form className="data-form cols" onSubmit={submit}>
      <Field label="Linked record"><select name="record" required>{result.data.map((row) => <option key={row.id} value={row.id}>{row.name}</option>)}</select></Field>
      <Field label="Field key"><input name="field" placeholder="national_id" pattern="[a-z][a-z0-9_]{0,39}" required /></Field>
      <Field label="Value to protect"><input name="value" type="password" maxLength={300} autoComplete="off" required /></Field>
      <Field label="Approved purpose"><select name="purpose"><PurposeOptions /></select></Field>
      <div><button className="data-button" disabled={action.busy}>Tokenize value</button></div>
    </form>}
    {token && <p>New token <code className="code-value">{token}</code></p>}
    {result.data?.filter((row) => row.masked.length).map((row) => <p key={row.id}>{row.name} · Masked fields {row.masked.join(", ")}</p>)}
  </Panel>;
}

export default function SecureWorkspace() {
  const { actor, loading } = useSession();
  const role = actor?.role;
  return <>
    <header className="page-heading"><h1>Secure access</h1><p>Protect linked data, verify access, and release personal data reports.</p></header>
    <div className="feature-stack" key={actor?.actor_id}>
      {loading && <Feedback loading />}
      {!loading && !role && <Panel title="Sign in to open this workspace"><div><Link href="/sign-in" className="data-link">Sign in</Link></div></Panel>}
      {(role === "company_developer" || role === "compliance_officer") && <Vault />}
      {role === "partner_vendor" && <Empty>Open Partners & corrections to view the partner inbox.</Empty>}
    </div>
  </>;
}
