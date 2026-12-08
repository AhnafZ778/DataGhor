"use client";

import Link from "next/link";

import { request } from "@/components/api";
import { dhakaTime, Empty, Feedback, Field, Panel, PurposeOptions, useAction, useRead } from "@/components/feature";
import { useSession } from "@/components/session";

import { base, Corrections } from "./corrections";

type Partner = { id: string; name: string; state: string };
type Subject = { id: string; label: string };
type Disclosure = { id: string; partner: string; purpose: string; customer_reference: string;
                    shared_at: string; shared_fields?: Record<string, string | null> };
type Notice = { action_id: string; action_type: string; customer_reference: string; delivered_at: string; acknowledged_at: string | null; field?: string; corrected_value?: string };
type Billing = { approval: string; sandbox: boolean; paid: boolean; configured: boolean; plan: string | null;
                 plans: { id: string; amount_bdt: number }[] };

function BillingPanel() {
  const result = useRead<Billing>(base + "/billing", true);
  const action = useAction();
  return <Panel title="Stripe Sandbox subscription">
    <Feedback error={result.error} loading={result.loading} /><Feedback {...action} />
    {result.data && <>
      <p>Trade license {result.data.approval} · {result.data.paid ? "Sandbox payment verified" : "Payment pending"}</p>
      {!result.data.configured && <p>Sandbox configuration is unavailable.</p>}
      {result.data.paid ? <div><Link href="/secure-access" className="data-link">Manage API keys</Link></div> :
        <form className="data-form" onSubmit={(event) => {
          event.preventDefault();
          const plan = new FormData(event.currentTarget).get("plan");
          void action.run(async () => {
            const result = await request<{ url: string }>(base + "/billing/checkout", {
              method: "POST", body: JSON.stringify({ plan }),
            });
            window.location.assign(result.url);
          });
        }}>
          <Field label="Monthly plan"><select name="plan" className="capitalize">
            {result.data.plans.map((plan) => <option key={plan.id} value={plan.id}>{plan.id} · BDT {new Intl.NumberFormat("en-BD").format(plan.amount_bdt)}</option>)}
          </select></Field>
          <div className="row-actions">
            <button className="data-button" disabled={action.busy || result.data.approval !== "approved" || !result.data.configured}>Open Stripe test checkout</button>
            <button className="data-button secondary" type="button" onClick={result.reload}>Refresh payment status</button>
          </div>
        </form>}
    </>}
  </Panel>;
}

function Sharing({ officer }: { officer: boolean }) {
  const result = useRead<Partner[]>(base + "/partners", true);
  const subjects = useRead<Subject[]>("/storage-retention/subjects", true);
  const history = useRead<Disclosure[]>(base + "/disclosures", officer);
  const action = useAction(() => { result.reload(); history.reload(); });
  return <>
    <Panel title="Partner sharing controls">
      <Feedback error={result.error || subjects.error} loading={result.loading} /><Feedback {...action} />
      {officer && <form className="data-form" onSubmit={(event) => {
        event.preventDefault();
        const form = event.currentTarget;
        const body = Object.fromEntries(new FormData(form));
        void action.run(async () => {
          await request(base + "/partners", { method: "POST", body: JSON.stringify(body) });
          form.reset();
        }, "Partner added.");
      }}>
        <Field label="Partner name"><input name="name" minLength={2} maxLength={120} required /></Field>
        <div><button className="data-button secondary" disabled={action.busy}>Add partner</button></div>
      </form>}
      {result.data?.length === 0 && <Empty>No sharing partners registered.</Empty>}
      {result.data?.map((row) => <article className="feature-row" key={row.id}>
        <div className="row-actions"><h3>{row.name}</h3><span className="status-label">{row.state}</span></div>
        {officer && <div className="row-actions">
          {[["active", "Resume sharing"], ["paused", "Pause sharing"], ["blocked", "Block partner"]].filter(([state]) => state !== row.state).map(([state, label]) =>
            <button type="button" key={state} className={"data-button " + (state === "blocked" ? "danger" : "secondary")} disabled={action.busy}
              onClick={() => void action.run(() => request(base + "/partners/" + row.id,
                { method: "PUT", body: JSON.stringify({ state }) }), "Partner sharing updated.")}>{label}</button>)}
        </div>}
      </article>)}
      {result.data && result.data.length > 0 && subjects.data && subjects.data.length > 0 && <form className="data-form cols" onSubmit={(event) => {
        event.preventDefault();
        const { partner, ...body } = Object.fromEntries(new FormData(event.currentTarget));
        void action.run(() => request(base + "/partners/" + partner + "/share",
          { method: "POST", body: JSON.stringify(body) }), "Disclosure delivered to the partner inbox.");
      }}>
        <Field label="Receiving partner"><select name="partner">{result.data.map((row) => <option value={row.id} key={row.id}>{row.name}</option>)}</select></Field>
        <Field label="Customer"><select name="subject_id">{subjects.data.map((row) => <option value={row.id} key={row.id}>{row.label}</option>)}</select></Field>
        <Field label="Sharing purpose"><select name="purpose"><PurposeOptions /></select></Field>
        <div><button className="data-button" disabled={action.busy}>Share with partner</button></div>
      </form>}
    </Panel>
    {officer && <Panel title="Disclosure history"><Feedback error={history.error} loading={history.loading} />
      {history.data?.length === 0 && <Empty>No disclosures recorded.</Empty>}
      {history.data?.map((row) => <p key={row.id}>{row.partner} · {row.purpose.replaceAll("_", " ")} · {dhakaTime(row.shared_at)}</p>)}
    </Panel>}
  </>;
}

function Inbox() {
  const result = useRead<Notice[]>(base + "/notices", true);
  const disclosures = useRead<Disclosure[]>(base + "/disclosures", true);
  const action = useAction(result.reload);
  return <>
    <Panel title="Partner inbox">
      <Feedback error={result.error} loading={result.loading} /><Feedback {...action} />
      {result.data?.length === 0 && <Empty>No correction or deletion notices assigned.</Empty>}
      {result.data?.map((row) => <article className="feature-row" key={row.action_id}>
        <h3>{row.action_type === "correction" ? "Correction notice" : "Deletion notice"}</h3>
        <p>Customer reference <code>{row.customer_reference}</code></p>
        <p>Received {dhakaTime(row.delivered_at)}</p>
        {row.corrected_value && <p>Corrected {row.field} · {row.corrected_value}</p>}
        {row.acknowledged_at ? <p>Acknowledged {dhakaTime(row.acknowledged_at)}</p> :
          <div><button className="data-button" disabled={action.busy} onClick={() => void action.run(
            () => request(base + "/notices/" + row.action_id + "/acknowledge", { method: "PUT" }), "Acknowledgment recorded.",
          )}>Acknowledge completed change</button></div>}
      </article>)}
    </Panel>
    <Panel title="Received disclosures"><Feedback error={disclosures.error} loading={disclosures.loading} />
      {disclosures.data?.length === 0 && <Empty>No available disclosures.</Empty>}
      {disclosures.data?.map((row) => <div className="feature-row" key={row.id}>
        <h3>{row.purpose.replaceAll("_", " ")}</h3><p>Customer reference <code>{row.customer_reference}</code></p><p>Received {dhakaTime(row.shared_at)}</p>
        {row.shared_fields && Object.entries(row.shared_fields).map(([field, value]) =>
          field !== "customer_reference" && value ? <p key={field}>{field} · {value}</p> : null,
        )}
      </div>)}
    </Panel>
  </>;
}

export default function PartnerWorkspace() {
  const { actor, loading } = useSession();
  const role = actor?.role;
  return <>
    <header className="page-heading"><h1>Partners & corrections</h1><p>Handle record changes, partner disclosures, and company subscriptions.</p></header>
    <div className="feature-stack" key={actor?.actor_id}>
      {loading && <Feedback loading />}
      {!loading && !role && <Panel title="Sign in to open this workspace"><div><Link href="/sign-in" className="data-link">Sign in</Link></div></Panel>}
      {role === "company_developer" && <BillingPanel />}
      {(role === "company_developer" || role === "compliance_officer") && <Sharing officer={role === "compliance_officer"} />}
      {(role === "compliance_officer" || role === "customer") && <Corrections customer={role === "customer"} />}
      {role === "partner_vendor" && <Inbox />}
      {role === "system_admin" && <Panel title="Company approval"><div><Link href="/secure-access" className="data-link">Review trade licenses</Link></div></Panel>}
    </div>
  </>;
}
