"use client";

import { Archive, UserMinus } from "lucide-react";
import { type FormEvent } from "react";

import { request } from "@/components/api";
import type { Role } from "@/components/session";

import { Badge, stamp } from "./record-panel";
import styles from "./styles.module.css";
import type { Archived, Erasure } from "./types";

type Run = (task: () => Promise<unknown>, message: string) => Promise<boolean>;

function Review({ id, busy, run }: { id: string; busy: boolean; run: Run }) {
  async function approve(event: FormEvent<HTMLFormElement>) {
    event.preventDefault();
    const form = new FormData(event.currentTarget);
    const reference = String(form.get("hold_reference") ?? "").trim();
    const review = String(form.get("hold_review_on") ?? "");
    await run(() => request("/storage-retention/erasures/" + id + "/approve", {
      method: "POST",
      body: JSON.stringify({ hold_reference: reference || null, hold_review_on: review || null }),
    }), "Erasure approved and queued.");
  }

  async function refuse(event: FormEvent<HTMLFormElement>) {
    event.preventDefault();
    const form = new FormData(event.currentTarget);
    await run(() => request("/storage-retention/erasures/" + id + "/refuse", {
      method: "POST", body: JSON.stringify({ reason: form.get("reason") }),
    }), "Refusal recorded.");
  }

  return (
    <details className={styles.details}>
      <summary>Review request</summary>
      <form className={styles.form} onSubmit={(event) => void approve(event)}>
        <p>Applicable VAT invoices are retained for five years. Open proceedings can extend retention.</p>
        <div className={styles.fields}>
          <label>Open proceeding reference<input name="hold_reference" maxLength={80} /></label>
          <label>Hold review date<input name="hold_review_on" type="date" /></label>
        </div>
        <div><button className={styles.button + " " + styles.primary} disabled={busy} type="submit">Approve and queue erasure</button></div>
      </form>
      <form className={styles.form} onSubmit={(event) => void refuse(event)}>
        <label>Written refusal reason<input name="reason" maxLength={180} required /></label>
        <div><button className={styles.button} type="submit" disabled={busy}>Refuse request</button></div>
      </form>
    </details>
  );
}

export function ErasurePanel({ items, archive, role, busy, run }: {
  items: Erasure[]; archive: Archived[]; role: Role; busy: boolean; run: Run;
}) {
  return (
    <>
      <section className={styles.panel} aria-labelledby="erasure-title">
        <div className={styles.heading}>
          <h2 id="erasure-title"><UserMinus size={20} aria-hidden /> Account erasure</h2>
          {role === "customer" && !items.some((item) => item.status !== "refused") &&
            <button className={styles.button + " " + styles.primary} disabled={busy} type="button" onClick={() => void run(() => request("/storage-retention/erasures", { method: "POST" }), "Erasure request submitted for review.")}>Request erasure</button>}
        </div>
        <p className={styles.hint}>Officer review, eligible record removal, and partner acknowledgment.</p>
        {items.length === 0 && <p className={styles.muted}>No erasure requests to show.</p>}
        <ul className={styles.rows}>
          {items.map((item) => (
            <li key={item.id}>
              <div className={styles.row}>
                <div>
                  <strong>Subject {item.subject_hint}</strong>
                  <p>Requested {stamp(item.requested_at)}</p>
                  {item.failure && <p>{item.failure}</p>}
                  {item.notices.map((notice) => <span key={notice.name} className={styles.notice}>{notice.name} · {notice.acknowledged ? "Acknowledged" : "Awaiting acknowledgment"}{notice.demo && " · demo notice"}</span>)}
                </div>
                <Badge status={item.status} />
                {role === "partner_vendor" && item.notices.some((notice) => notice.demo && !notice.acknowledged) && (
                  <button className={styles.button} disabled={busy} type="button" onClick={() => void run(() => request("/storage-retention/erasures/" + item.id + "/demo-ack", { method: "POST" }), "Demo notice acknowledged.")}>Acknowledge demo notice</button>
                )}
              </div>
              {role === "compliance_officer" && item.status === "pending_review" && <Review id={item.id} busy={busy} run={run} />}
            </li>
          ))}
        </ul>
      </section>
      {role === "compliance_officer" && (
        <section className={styles.panel} aria-labelledby="archive-title">
          <div className={styles.heading}><h2 id="archive-title"><Archive size={20} aria-hidden /> Retained VAT records</h2></div>
          <p className={styles.hint}>Restricted archive for applicable records and open proceedings.</p>
          {archive.length === 0 && <p className={styles.muted}>No retained records to show.</p>}
          <ul className={styles.rows}>
            {archive.map((item) => (
              <li className={styles.row} key={item.id}>
                <div><strong>{item.invoice_ref}</strong><p>{item.legal_basis} · Retention through {item.expires_on}</p>
                  {item.hold_reference && <p>Hold {item.hold_reference} · Review {item.hold_review_on}</p>}
                </div>
                {item.hold_reference && <button className={styles.button} disabled={busy} type="button" onClick={() => void run(() => request("/storage-retention/archive/" + item.id + "/release-hold", { method: "POST" }), "Proceeding hold released.")}>Release hold</button>}
              </li>
            ))}
          </ul>
        </section>
      )}
    </>
  );
}
