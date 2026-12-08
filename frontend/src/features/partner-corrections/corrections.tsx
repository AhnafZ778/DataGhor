"use client";

import type { FormEvent } from "react";

import { request } from "@/components/api";
import { dhakaTime, Empty, Feedback, Field, Panel, useAction, useRead } from "@/components/feature";

export const base = "/partner-corrections";
type Notice = { partner: string; delivered_at: string; acknowledged_at: string | null };
type Correction = {
  id: string; field: string; status: string; proposed_value: string; document_kind: string;
  refusal_reason?: string; corrected_at?: string; customer_notified_at?: string;
  notification_due_at?: string; reporting_reference?: string; notices: Notice[];
};

export function Corrections({ customer }: { customer: boolean }) {
  const result = useRead<Correction[]>(base + "/corrections", true);
  const action = useAction(result.reload);
  function submit(event: FormEvent<HTMLFormElement>) {
    event.preventDefault();
    const form = event.currentTarget;
    const body = new FormData(form);
    void action.run(async () => {
      await request(base + "/corrections", { method: "POST", body });
      form.reset();
    }, "Correction submitted for officer review.");
  }
  return <>
    {customer && <Panel title="Request a correction">
      <p>For this demo, upload a synthetic NID or passport image for manual review.</p>
      <form className="data-form" onSubmit={submit}>
        <Field label="Field to correct"><select name="field"><option value="name">Name</option><option value="address">Address</option></select></Field>
        <Field label="Correct value"><input name="value" required minLength={2} maxLength={240} /></Field>
        <Field label="Evidence type"><select name="document_kind"><option value="nid">National ID</option><option value="passport">Passport</option></select></Field>
        <Field label="Evidence image"><input type="file" name="evidence" accept="image/png,image/jpeg" required /></Field>
        <div><button className="data-button" disabled={action.busy}>Submit correction</button></div>
      </form>
    </Panel>}
    <Panel title={customer ? "My correction requests" : "Correction review"}>
      <Feedback error={result.error} loading={result.loading} /><Feedback {...action} />
      {result.data?.length === 0 && <Empty>No correction requests.</Empty>}
      {result.data?.map((row) => <article className="feature-row" key={row.id}>
        <div className="row-actions"><h3>{row.field === "name" ? "Name correction" : "Address correction"}</h3><span className="status-label">{row.status}</span></div>
        <p>Proposed value {row.proposed_value}</p>
        {row.refusal_reason && <p>Written reason · {row.refusal_reason}</p>}
        {row.corrected_at && <p>Corrected {dhakaTime(row.corrected_at)} Dhaka time</p>}
        {row.customer_notified_at && <p>Customer notified in DataGhor {dhakaTime(row.customer_notified_at)}</p>}
        {row.notification_due_at && <p>Notification deadline {dhakaTime(row.notification_due_at)} Dhaka time</p>}
        {row.notices.map((notice) => <p key={notice.partner}>{notice.partner} · {notice.acknowledged_at ? "Acknowledged " + dhakaTime(notice.acknowledged_at) : "In partner inbox since " + dhakaTime(notice.delivered_at)}</p>)}
        {row.reporting_reference && <p>Reporting reference {row.reporting_reference}</p>}
        {!customer && row.status === "pending" && <>
          <div><a className="data-link secondary" href={"/api/v1" + base + "/corrections/" + row.id + "/evidence"} target="_blank" rel="noreferrer">View evidence for manual review</a></div>
          <div><button className="data-button" disabled={action.busy} onClick={() => void action.run(() => request(
            base + "/corrections/" + row.id + "/decision", { method: "PUT", body: JSON.stringify({ approve: true }) },
          ), "Source record corrected and notices recorded.")}>Approve correction</button></div>
          <form className="data-form" onSubmit={(event) => {
            event.preventDefault();
            const refusal_reason = new FormData(event.currentTarget).get("reason");
            void action.run(() => request(base + "/corrections/" + row.id + "/decision",
              { method: "PUT", body: JSON.stringify({ approve: false, refusal_reason }) }), "Written refusal sent to customer inbox.");
          }}>
            <Field label="Written refusal reason"><input name="reason" minLength={5} maxLength={400} required /></Field>
            <div><button className="data-button danger" disabled={action.busy}>Refuse correction</button></div>
          </form>
        </>}
        {!customer && row.status === "approved" && !row.reporting_reference && <form className="data-form" onSubmit={(event) => {
          event.preventDefault();
          const reference = new FormData(event.currentTarget).get("reference");
          void action.run(() => request(base + "/corrections/" + row.id + "/reporting",
            { method: "PUT", body: JSON.stringify({ reference }) }), "Reporting reference recorded.");
        }}>
          <Field label="Reporting or propagation reference, if applicable"><input name="reference" minLength={4} maxLength={120} required /></Field>
          <div><button className="data-button secondary" disabled={action.busy}>Record reference</button></div>
        </form>}
      </article>)}
    </Panel>
  </>;
}
