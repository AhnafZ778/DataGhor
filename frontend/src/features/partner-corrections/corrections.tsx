"use client";
// Owner: Tabassum Islam Masratul

import { useState, type FormEvent } from "react";

import { sources } from "@/components/legal-sources";
import { request, requestNoContent } from "@/components/api";
import { dhakaTime, Empty, Feedback, Field, Panel, useAction, useRead } from "@/components/feature";

export const base = "/partner-corrections";
type Notice = { partner: string; delivered_at: string; acknowledged_at: string | null };
type Correction = {
  id: string; field: string; status: string; proposed_value: string; document_kind: string;
  refusal_reason?: string; corrected_at?: string; customer_notified_at?: string;
  notification_due_at?: string; reporting_reference?: string; notices: Notice[];
};

type CustomerNotice = { id: string; status: string; reason?: string; created_at: string; read_at?: string; email_sent_at?: string };

function CustomerNotices() {
  const path = base + "/customer-notices";
  const result = useRead<CustomerNotice[]>(path, true);
  const action = useAction(result.reload);
  return <Panel title="Correction notices">
    <Feedback loading={result.loading} error={result.error} /><Feedback {...action} />
    {result.data?.length === 0 && <Empty>No correction notices.</Empty>}
    {result.data?.map((notice) => <article className="feature-row" key={notice.id}>
      <h3>Correction {notice.status}</h3>
      <p>{dhakaTime(notice.created_at)} · {notice.read_at ? "Read" : "Unread"}{notice.email_sent_at ? " · Email accepted by mail server" : ""}</p>
      {notice.reason && <p>{notice.reason}</p>}
      {!notice.read_at && <div><button className="data-button secondary" disabled={action.busy} onClick={() =>
        void action.run(() => requestNoContent(path + "/" + notice.id + "/read", { method: "PUT" }), "Notice marked as read.")}>Mark as read</button></div>}
    </article>)}
  </Panel>;
}

export function Corrections({ customer, subject }: { customer: boolean; subject?: string }) {
  const result = useRead<Correction[]>(base + "/corrections" + (subject ? "?subject_id=" + subject : ""), true, subject, subject ? 3_000 : undefined);
  const action = useAction(result.reload);
  const [ocr, setOcr] = useState<{ id: string; text: string }>();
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
    {customer && <CustomerNotices />}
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
        <div className="row-actions"><h3>{row.field === "name" ? "Name correction" : "Address correction"}</h3><span className="status-label">{row.status === "appealed" ? "Appeal pending" : row.status}</span></div>
        {subject && <p>Request <code className="request-reference">{row.id}</code></p>}
        <p>Proposed value {row.proposed_value}</p>
        {row.refusal_reason && <p>{row.status === "refused" ? "Written reason" : "Previous refusal"} · {row.refusal_reason}</p>}
        {row.corrected_at && <p>Corrected {dhakaTime(row.corrected_at)} Dhaka time</p>}
        {row.customer_notified_at && <p>Decision recorded {dhakaTime(row.customer_notified_at)}</p>}
        {row.notification_due_at && <p>Notification deadline {dhakaTime(row.notification_due_at)} Dhaka time · <a href={sources.correction}>PDPA §12(4)</a></p>}
        {row.notices.map((notice) => <p key={notice.partner}>{notice.partner} · {notice.acknowledged_at ? "Acknowledged " + dhakaTime(notice.acknowledged_at) : "In partner inbox since " + dhakaTime(notice.delivered_at)}</p>)}
        {row.reporting_reference && <p>Reporting reference {row.reporting_reference}</p>}
        {customer && row.status === "refused" && <div>
          <button type="button" className="data-button secondary" disabled={action.busy} onClick={() => void action.run(
            () => request(base + "/corrections/" + row.id + "/appeal", {
              method: "PUT", body: JSON.stringify({ refused_at: row.customer_notified_at ?? null }),
            }),
            "Appeal sent for officer review.",
          )}>Appeal refusal</button>
        </div>}
        {!customer && (row.status === "pending" || row.status === "appealed") && <>
          <div><a className="data-link secondary" href={"/api/v1" + base + "/corrections/" + row.id + "/evidence"} target="_blank" rel="noreferrer">View evidence for manual review</a></div>
          <div><button className="data-button secondary" disabled={action.busy} type="button" onClick={() => void action.run(async () => {
            const result = await request<{ text: string }>(base + "/corrections/" + row.id + "/evidence/read", { method: "POST" });
            setOcr({ id: row.id, text: result.text });
          }, "Text extracted for manual review.")}>Read evidence text</button></div>
          {ocr?.id === row.id && <p className="code-value" style={{ whiteSpace: "pre-wrap" }}>{ocr.text || "No text recognized. Inspect the image."}</p>}
          <div><button className="data-button" disabled={action.busy} onClick={() => void action.run(() => request(
            base + "/corrections/" + row.id + "/decision", {
              method: "PUT", body: JSON.stringify({
                approve: true, appeal_refused_at: row.status === "appealed" ? row.customer_notified_at : null,
              }),
            },
          ), "Correction approved. Source and partner updates are tracked separately.")}>Approve correction</button></div>
          <form className="data-form" onSubmit={(event) => {
            event.preventDefault();
            const refusal_reason = new FormData(event.currentTarget).get("reason");
            void action.run(() => request(base + "/corrections/" + row.id + "/decision", {
              method: "PUT", body: JSON.stringify({
                approve: false, refusal_reason, appeal_refused_at: row.status === "appealed" ? row.customer_notified_at : null,
              }),
            }), "Written refusal sent to customer inbox.");
          }}>
            <Field label="Written refusal reason"><input name="reason" minLength={5} maxLength={400} required /></Field>
            <div><button className="data-button danger" disabled={action.busy}>Refuse correction</button></div>
          </form>
        </>}
        {!customer && row.status === "approved" && <a className="data-link secondary"
          href={"/api/v1" + base + "/corrections/" + row.id + "/reporting-packet"}>Download reporting packet</a>}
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
