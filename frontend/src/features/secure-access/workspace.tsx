"use client";
// Owner: Noshin Anjum Nijhum

import Link from "next/link";
import { useState, type FormEvent } from "react";

import { request, requestNoContent } from "@/components/api";
import { dhakaTime, Empty, Feedback, Field, Panel, PurposeOptions, useAction, useRead } from "@/components/feature";
import { useSession } from "@/components/session";

const base = "/secure-access";
type Application = { company_id: string; company_name: string; state: string; trade_license: string; registration_number: string; officer_email: string };
type KeyList = { approval: string; paid: boolean; entitlement?: string | null; plan?: string; keys: { id: string; hint: string; revoked: boolean; paused_case_id?: string | null; export_scope?: {mode: string; source: string; limit: number} | null; vault_purposes?: string[] | null }[] };
type RecordRow = { id: string; name: string; subject_id: string; masked: string[] };
type SubjectRow = { id: string; label: string };
type ExportRow = { id: string; state: string; created_at: string; source_collected: boolean };

function Approval() {
  const result = useRead<Application[]>(base + "/applications", true);
  const action = useAction(result.reload);
  return <Panel title="Trade-license review">
    <Feedback error={result.error} loading={result.loading} />
    <Feedback {...action} />
    {result.data?.length === 0 && <Empty>No company applications.</Empty>}
    {result.data?.map((row) => <div className="feature-row" key={row.company_id}>
      <div className="row-actions"><h3>{row.company_name}</h3><span className="status-label">{row.state}</span></div>
      <p>Trade license {row.trade_license} · TIN or BIN {row.registration_number}</p>
      <p>Officer {row.officer_email}</p>
      {row.state === "pending" && <div><button className="data-button" disabled={action.busy} onClick={() => void action.run(
        () => request(base + "/applications/" + row.company_id + "/approve", { method: "PUT" }), "Trade-license approval recorded.",
      )}>Approve verified trade license</button></div>}
    </div>)}
  </Panel>;
}

function Keys() {
  const {pairing} = useSession();
  const result = useRead<KeyList>(base + "/keys", true);
  const action = useAction(result.reload);
  const [key, setKey] = useState("");
  const [scope, setScope] = useState("");
  return <Panel title="Company API keys">
    <Feedback error={result.error} loading={result.loading} />
    <Feedback {...action} />
    {result.data && <>
      <p>Trade license {result.data.approval} · {result.data.entitlement === "local_fixture" ? "Local Sandbox entitlement fixture" :
        result.data.paid ? "Stripe Sandbox payment verified" : "Awaiting verified sandbox payment"}</p>
      <div className="row-actions">
        {pairing ? <Link className="data-link" href="/">Manage Padma Market connection</Link> : <>
        <select className="feature-select" aria-label="Vault recovery scope" value={scope} onChange={(event) => setScope(event.target.value)}>
          <option value="">No vault recovery</option>
          <option value="identity_check">Recover identity data</option>
          <option value="home_delivery">Recover delivery data</option>
          <option value="promo_sms">Recover promotion data</option>
        </select>
        <button className="data-button" disabled={action.busy || result.data.approval !== "approved" || !result.data.paid}
          onClick={() => void action.run(async () => {
            const response = await request<{ key: string }>(base + "/keys", { method: "POST", body: JSON.stringify({ vault_purposes: scope ? [scope] : [] }) });
            setKey(response.key);
          }, "API key issued.")}>Issue API key</button></>}
        <button className="data-button secondary" onClick={result.reload}>Refresh status</button>
        <Link href="/partner-corrections" className="data-link secondary">Sandbox billing</Link>
      </div>
      {key && <div className="alert"><p>Copy the new key now. The workspace will only show its last eight characters later.</p><code className="code-value">{key}</code></div>}
      {result.data.keys.map((row) => <div className="feature-row" key={row.id}>
        <div className="row-actions"><code>…{row.hint}</code><span className="status-label">{row.revoked ? "Revoked" : row.paused_case_id ? "Paused" : "Active"}</span>
          {row.paused_case_id && <Link className="data-link secondary" href={"/?case="+row.paused_case_id+"#protection"}>Review pause</Link>}<span>{row.export_scope ? (row.export_scope.mode === "courier" ? "Courier · " : row.export_scope.mode === "sms" ? "SMS · " : "Staff exports · ") + row.export_scope.source + " · limit " + row.export_scope.limit : row.vault_purposes == null ? "Legacy recovery scope" : row.vault_purposes.join(", ") || "No vault recovery"}</span>
          {!row.revoked && <button className="data-button danger" disabled={action.busy}
            onClick={() => void action.run(() => requestNoContent(base + "/keys/" + row.id, { method: "DELETE" }), "API key revoked.")}>Revoke</button>}
        </div>
      </div>)}
    </>}
  </Panel>;
}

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

function PermissionCheck() {
  const result = useRead<SubjectRow[]>("/storage-retention/subjects", true);
  const action = useAction();
  const [answer, setAnswer] = useState<string>();
  return <Panel title="Live permission check">
    <Feedback error={result.error} loading={result.loading} /><Feedback {...action} />
    {result.data?.length === 0 && <Empty>No linked customers to check.</Empty>}
    {result.data && result.data.length > 0 && <form className="data-form cols" onSubmit={(event) => {
      event.preventDefault();
      setAnswer(undefined);
      const body = Object.fromEntries(new FormData(event.currentTarget));
      void action.run(async () => {
        const checked = await request<{ allowed: boolean }>(base + "/permission-preview", { method: "POST", body: JSON.stringify(body) });
        setAnswer(checked.allowed ? "Allowed · Current customer permission permits this action." : "Blocked · The customer has not granted this permission.");
      });
    }}>
      <Field label="Customer"><select name="subject_id">{result.data.map((row) => <option key={row.id} value={row.id}>{row.label}</option>)}</select></Field>
      <Field label="Purpose"><select name="purpose"><PurposeOptions /></select></Field>
      <div><button className="data-button" disabled={action.busy}>Check permission</button></div>
    </form>}
    <Feedback message={answer} />
  </Panel>;
}

export function Exports({ customer, subject }: { customer: boolean; subject?: string }) {
  const result = useRead<ExportRow[]>(base + "/exports" + (subject ? "?subject_id=" + subject : ""), true, subject, subject ? 3_000 : undefined);
  const action = useAction(result.reload);
  return <Panel title={customer ? "Download my data" : "Data export review"}>
    <Feedback error={result.error} loading={result.loading} /><Feedback {...action} />
    {customer && <div><button className="data-button" disabled={action.busy}
      onClick={() => void action.run(() => request(base + "/exports", { method: "POST" }), "Export request created.")}>Request PDF and JSON</button></div>}
    {result.data?.length === 0 && <Empty>No data exports requested.</Empty>}
    {result.data?.map((row) => <article className="feature-row" key={row.id}>
      <div className="row-actions"><h3>Requested {dhakaTime(row.created_at)}</h3><span className="status-label">{row.state.replace("_", " ")}</span></div>
      {subject && <p>Request <code className="request-reference">{row.id}</code></p>}
      {customer && (row.state === "ready" || row.state === "approved") && <div className="row-actions">
        {["pdf", "json"].map((format) => <a key={format} href={"/api/v1" + base + "/exports/" + row.id + "/" + format} className="data-link secondary" download>
          Download {format.toUpperCase()}
        </a>)}
      </div>}
      {!customer && row.source_collected && <p>Storefront snapshot collected</p>}
      {subject && row.state === "pending_review" && !row.source_collected && <p>Waiting for storefront snapshot</p>}
      {!customer && row.state === "pending_review" && <div className="row-actions">
        {[true, false].map((approve) => <button key={String(approve)} className={"data-button" + (approve ? "" : " danger")}
          disabled={action.busy || (approve && !!subject && !row.source_collected)} onClick={() => void action.run(() => request(base + "/exports/" + row.id + "/review",
            { method: "PUT", body: JSON.stringify({ approve }) }), "Export decision saved.")}>{approve ? "Approve release" : "Refuse release"}</button>)}
      </div>}
    </article>)}
  </Panel>;
}

export default function SecureWorkspace() {
  const { actor, loading } = useSession();
  const role = actor?.role;
  return <>
    <header className="page-heading"><h1>Secure access</h1></header>
    <div className="feature-stack" key={actor?.actor_id}>
      {loading && <Feedback loading />}
      {!loading && !role && <Panel title="Sign in to open this workspace"><div><Link href="/sign-in" className="data-link">Sign in</Link></div></Panel>}
      {role === "system_admin" && <Approval />}
      {role === "company_developer" && <Keys />}
      {(role === "compliance_officer" || role === "customer") && <Exports customer={role === "customer"} />}
      {(role === "company_developer" || role === "compliance_officer") && <details className="feature-panel">
        <summary>Integration tools</summary><Vault /><PermissionCheck />
      </details>}
      {role === "partner_vendor" && <Empty>Open Partners & corrections to view the partner inbox.</Empty>}
    </div>
  </>;
}
