"use client";

import Link from "next/link";

import { request } from "@/components/api";
import { Feedback, Field, Panel, useAction, useRead } from "@/components/feature";
import { useSession } from "@/components/session";

const base = "/partner-corrections";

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

export default function PartnerWorkspace() {
  const { actor, loading } = useSession();
  const role = actor?.role;
  return <>
    <header className="page-heading"><h1>Partners & corrections</h1><p>Handle record changes, partner disclosures, and company subscriptions.</p></header>
    <div className="feature-stack" key={actor?.actor_id}>
      {loading && <Feedback loading />}
      {!loading && !role && <Panel title="Sign in to open this workspace"><div><Link href="/sign-in" className="data-link">Sign in</Link></div></Panel>}
      {role === "company_developer" && <BillingPanel />}
      {role === "system_admin" && <Panel title="Company approval"><div><Link href="/secure-access" className="data-link">Review trade licenses</Link></div></Panel>}
    </div>
  </>;
}
