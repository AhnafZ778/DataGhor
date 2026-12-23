"use client";
// Owner: Ahnaf Zakaria

import { Archive, UserMinus } from "lucide-react";
import { useState, type FormEvent } from "react";

import { useRead } from "@/components/feature";
import { request, requestNoContent } from "@/components/api";
import { sources } from "@/components/legal-sources";
import { useSession, type Role } from "@/components/session";

import { ErasurePicker, type Account } from "./erasure-picker";
import { Badge, stamp } from "./record-panel";
import styles from "./styles.module.css";
import type { Archived, Erasure } from "./types";

type Run = (task: () => Promise<unknown>, message: string) => Promise<unknown>;

type Exception = { id: string; record_id: string; basis: string; expires_on: string | null; review_on: string | null;
  proceeding: string | null; released_at: string | null; archived: boolean; purged_at: string | null };

function Exceptions({ item, busy, run }: { item: Erasure; busy: boolean; run: Run }) {
  const path = "/storage-retention/erasures/" + item.id;
  const pending = item.status === "pending_review";
  const records = useRead<{ id: string; label: string }[]>(path + "/retainable-records", pending);
  const exceptions = useRead<Exception[]>(path + "/retention-exceptions", true);
  return <>
    {pending && !!records.data?.length && <form className={styles.form} onSubmit={(event) => {
      event.preventDefault();
      const form = event.currentTarget;
      const data = Object.fromEntries(new FormData(form));
      void run(async () => {
        await request(path + "/retention-exceptions", { method: "PUT", body: JSON.stringify({
          ...data, expires_on: data.expires_on || null, review_on: data.review_on || null, proceeding: data.proceeding || null,
        }) });
        exceptions.reload();
        form.reset();
      }, "Record-specific legal exception saved.");
    }}>
      <label>Record to retain<select name="record_id">{records.data.map(record => <option key={record.id} value={record.id}>{record.label}</option>)}</select></label>
      <label>Legal basis<input name="basis" minLength={8} maxLength={240} required /></label>
      <div className={styles.fields}>
        <label>Expiry date<input type="date" name="expires_on" /></label>
        <label>Proceeding reference<input name="proceeding" maxLength={120} /></label>
        <label>Proceeding review date<input type="date" name="review_on" /></label>
      </div>
      <div><button className={styles.button} disabled={busy}>Save retention exception</button></div>
    </form>}
    {exceptions.error && <p role="alert">{exceptions.error}</p>}
    {exceptions.data?.map(entry => <div className={styles.notice} key={entry.id}>
      <strong>{records.data?.find(record => record.id === entry.record_id)?.label ?? "Record " + entry.record_id.slice(0, 8)}</strong>
      <p>{entry.basis}{entry.expires_on ? " · Expires " + entry.expires_on : ""}</p>
      {entry.proceeding && <p>{entry.proceeding} · {entry.released_at ? "Released" : "Review " + entry.review_on}</p>}
      {entry.archived && <a className="data-link secondary" href={"/api/v1" + path + "/retention-exceptions/" + entry.id + "/document"}>Download retained record</a>}
      {entry.purged_at && <p>Purged {stamp(entry.purged_at)}</p>}
      {(pending || entry.proceeding && !entry.released_at) && <button className={styles.button} type="button" disabled={busy}
        onClick={() => void run(async () => {
          await requestNoContent(path + "/retention-exceptions/" + entry.id, {method: "DELETE"});
          exceptions.reload();
        }, pending ? "Retention exception removed." : "Proceeding released.")}>{pending ? "Remove exception" : "Release record hold"}</button>}
    </div>)}
  </>;
}

function Review({ id, label, busy, run }: { id: string; label: string; busy: boolean; run: Run }) {
  async function approve(event: FormEvent<HTMLFormElement>) {
    event.preventDefault();
    const form = new FormData(event.currentTarget);
    const reference = String(form.get("hold_reference") ?? "").trim();
    const review = String(form.get("hold_review_on") ?? "");
    await run(() => request("/storage-retention/erasures/" + id + "/approve", {
      method: "POST",
      body: JSON.stringify({ hold_reference: reference || null, hold_review_on: review || null, defer_for_proceeding: !!reference }),
    }), reference ? "Erasure approved and held for the proceeding." : "Erasure approved and queued.");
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
        <p>Approving erasure for <strong>{label}</strong> can permanently remove this account’s records.</p>
        <p><a href={sources.vat}>VAT Act §107</a> · <a href={sources.erasure}>PDPA §13</a></p>
        <div className={styles.fields}>
          <label>Proceeding reference (optional)<input name="hold_reference" maxLength={80} /></label>
          <label>Hold review date<input name="hold_review_on" type="date" /></label>
        </div>
        <div><button className={styles.button + " " + styles.primary} disabled={busy} type="submit">Approve erasure</button></div>
      </form>
      <form className={styles.form} onSubmit={(event) => void refuse(event)}>
        <label>Written refusal reason<input name="reason" maxLength={180} required /></label>
        <div><button className={styles.button} type="submit" disabled={busy}>Refuse request</button></div>
      </form>
    </details>
  );
}

type PanelProps = {
  chooser?: boolean;
  scoped?: boolean; items: Erasure[]; archive: Archived[]; role: Role; busy: boolean; run: Run;
};
export function ErasurePanel(props: PanelProps) {
  const [account,setAccount] = useState<Account|null>(null);
  const [open,setOpen] = useState(()=>!!props.chooser && typeof window!=="undefined" && window.location.hash==="#choose-erasure-account");
  function select(next:Account|null, show=false) {
    setOpen(show);
    setAccount(next);
    if (!next && !show) requestAnimationFrame(()=>document.getElementById("choose-erasure-account")?.focus());
  }
  return <AccountView key={account?.id ?? "all"} {...props} open={open} account={account} select={select}/>;
}

function AccountView({items: all, archive, role, busy, run, scoped, chooser, open, account, select}: PanelProps & {
  open:boolean; account:Account|null; select:(a:Account|null,open?:boolean)=>void;
}) {
  const {actor,demoEnabled}=useSession();
  const reviewer=role==="compliance_officer";
  const selected=useRead<Erasure[]>("/storage-retention/erasures?subject_id="+account?.id,
    !!account && reviewer,account?.id,2500);
  const items=account ? selected.data ?? [] : all;
  const manage:Run = async(task,message)=>{
    const result=await run(task,message);
    if (account && reviewer) selected.reload();
    return result;
  };
  return (
    <>
      <section id="account-erasure" className={styles.panel} aria-labelledby="erasure-title">
        <div className={styles.heading}>
          <h2 id="erasure-title"><UserMinus size={20} aria-hidden /> Account erasure</h2>
          {scoped && reviewer && demoEnabled && actor?.demo &&
            <a className="data-link secondary" href="/storage-retention#choose-erasure-account">Choose another account</a>}
          {role === "customer" && !items.some((item) => item.status !== "refused") &&
            <button className={styles.button + " " + styles.primary} disabled={busy} type="button" onClick={() => void run(() => request("/storage-retention/erasures", { method: "POST" }), "Erasure request submitted for review.")}>Request erasure</button>}
        </div>
        {chooser && <ErasurePicker open={open} account={account} select={select} reviewer={reviewer} busy={busy}
          current={selected.data} refresh={selected.reload}/>}
        {account && reviewer && selected.error && <p role="alert">{selected.error}</p>}
        {account && reviewer && selected.loading && <p role="status">Checking requests…</p>}
        {role!=="company_developer" && !account && items.length === 0 && <p className={styles.muted}>No erasure requests to show.</p>}
        <ul className={styles.rows}>
          {items.map((item) => (
            <li key={item.id}>
              <div className={styles.row}>
                <div>
                  <strong>{item.account_reference ?? "Subject "+item.subject_hint}</strong>
                  {scoped && <p>Request <code className="request-reference">{item.id}</code></p>}
                  {item.source_pending && <p>Awaiting storefront acknowledgment</p>}
                  {item.status === "proceeding_hold" && <p>Hold {item.hold_reference} · Review {item.hold_review_on}</p>}
                  <p>Requested {stamp(item.requested_at)}</p>
                  {item.failure && <p>{item.failure}</p>}
                  {item.notices.map((notice) => <span key={notice.name} className={styles.notice}>{notice.name} · {notice.acknowledged ? "Acknowledged" : "Awaiting acknowledgment"}{notice.demo && " · demo notice"}</span>)}
                </div>
                <Badge status={item.status} />
                {role === "partner_vendor" && item.notices.some((notice) => notice.demo && !notice.acknowledged) && (
                  <button className={styles.button} disabled={busy} type="button" onClick={() => void run(() => request("/storage-retention/erasures/" + item.id + "/demo-ack", { method: "POST" }), "Demo notice acknowledged.")}>Acknowledge demo notice</button>
                )}
              </div>
              {role === "compliance_officer" && item.status === "proceeding_hold" && <button className={styles.button} disabled={busy} type="button"
                onClick={() => void run(() => requestNoContent("/storage-retention/erasures/" + item.id + "/release-proceeding", { method: "POST" }), "Proceeding released. Erasure queued.")}>Release proceeding hold</button>}
              {role === "compliance_officer" && <details className={styles.details}>
                <summary>Record-specific retention</summary><Exceptions item={item} busy={busy} run={run} />
              </details>}
              {role === "compliance_officer" && item.status === "pending_review" && <Review id={item.id} label={item.account_reference ?? "Subject "+item.subject_hint} busy={busy} run={manage} />}
            </li>
          ))}
        </ul>
      </section>
      {role === "compliance_officer" && !scoped && (
        <section className={styles.panel} aria-labelledby="archive-title">
          <div className={styles.heading}><h2 id="archive-title"><Archive size={20} aria-hidden /> Retained VAT records</h2></div>
          <p className={styles.hint}>Restricted archive for applicable records and open proceedings.</p>
          {archive.length === 0 && <p className={styles.muted}>No retained records to show.</p>}
          <ul className={styles.rows}>
            {archive.map((item) => (
              <li className={styles.row} key={item.id}>
                <div><strong>{item.invoice_ref}</strong><p><a href={sources.vat}>{item.legal_basis}</a> · Retention through {item.expires_on}</p>
                  {item.hold_reference && <p>Hold {item.hold_reference} · Review {item.hold_review_on}</p>}
                </div>
                {item.hold_reference && <button className={styles.button} disabled={busy} type="button" onClick={() => void run(() => requestNoContent("/storage-retention/archive/" + item.id + "/release-hold", { method: "POST" }), "Proceeding hold released.")}>Release hold</button>}
              </li>
            ))}
          </ul>
        </section>
      )}
    </>
  );
}
