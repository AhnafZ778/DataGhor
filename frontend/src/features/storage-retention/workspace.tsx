"use client";

import { ListChecks } from "lucide-react";
import { useEffect, useRef, useState } from "react";

import { request } from "@/components/api";
import { useSession, type Actor } from "@/components/session";

import { ErasurePanel } from "./erasure-panel";
import { RecordPanel, stamp } from "./record-panel";
import styles from "./styles.module.css";
import type { Archived, ChainCheck, Erasure, Receipt, RecordItem, Subject } from "./types";

const base = "/storage-retention";
const purposes: Record<string, string> = {
  identity_check: "Identity check", home_delivery: "Home delivery", promo_sms: "Promo SMS",
};
type Snapshot = { records: RecordItem[]; subjects: Subject[]; receipts: Receipt[]; erasures: Erasure[]; archive: Archived[] };

async function snapshot(role: Actor["role"]): Promise<Snapshot> {
  const officer = role === "compliance_officer";
  const canReadStorage = officer || role === "company_developer";
  const canReadErasure = officer || role === "customer" || role === "partner_vendor";
  const [records, subjects, receipts, erasures, archive] = await Promise.all([
    canReadStorage ? request<RecordItem[]>(base + "/records") : [],
    canReadStorage ? request<Subject[]>(base + "/subjects") : [],
    officer ? request<Receipt[]>(base + "/receipts") : [],
    canReadErasure ? request<Erasure[]>(base + "/erasures") : [],
    officer ? request<Archived[]>(base + "/archive") : [],
  ]);
  return { records, subjects, receipts, erasures, archive };
}

function StorageSession({ actor }: { actor: Actor }) {
  const [data, setData] = useState<Snapshot | null>(null);
  const [error, setError] = useState("");
  const [refreshError, setRefreshError] = useState("");
  const revision = useRef(0);
  const [message, setMessage] = useState("");
  const [busy, setBusy] = useState(false);
  const [chain, setChain] = useState<ChainCheck | null>(null);

  useEffect(() => {
    let live = true;
    async function refresh() {
      const started = ++revision.current;
      try {
        const next = await snapshot(actor.role);
        if (live && started === revision.current) {
          setData(next);
          setRefreshError("");
        }
      } catch (err) {
        if (live && started === revision.current) setRefreshError(err instanceof Error ? err.message : "The storage workspace is unavailable.");
      }
    }
    void refresh();
    const timer = setInterval(() => { void refresh(); }, 2500);
    return () => { live = false; clearInterval(timer); };
  }, [actor.role]);

  async function run(task: () => Promise<unknown>, success: string) {
    setBusy(true);
    setError("");
    setMessage("");
    try {
      await task();
      setMessage(success);
      const started = ++revision.current;
      try {
        const next = await snapshot(actor.role);
        if (started === revision.current) {
          setData(next);
          setRefreshError("");
        }
      } catch { setRefreshError("The action completed. Refreshing the workspace failed."); }
      return true;
    } catch (err) {
      setError(err instanceof Error ? err.message : "The action failed.");
      return false;
    } finally {
      setBusy(false);
    }
  }

  return (
    <>
      {(error || refreshError) && <p className="alert error" role="alert">{error || refreshError}</p>}
      {message && <p className="sr-only" role="status">{message}</p>}
      {!data && !error && !refreshError && <p role="status">Loading storage activity…</p>}
      {data && (
        <>
          {actor.role === "compliance_officer" && <div className={styles.statusStrip}>
            <div className={styles.stat}><span>Synced records</span><strong>{data.records.filter((item) => item.status === "synced").length}</strong></div>
            <div className={styles.stat}><span>Consent receipts</span><strong>{data.receipts.length}</strong></div>
            <div className={styles.stat}><span>Open erasures</span><strong>{data.erasures.filter((item) => item.status !== "verified" && item.status !== "refused").length}</strong></div>
          </div>}
          {(actor.role === "company_developer" || actor.role === "compliance_officer") &&
            <RecordPanel records={data.records} subjects={data.subjects} busy={busy} run={run} />}
          {actor.role === "compliance_officer" && <section className={styles.panel} aria-labelledby="receipts-title">
            <div className={styles.heading}>
              <h2 id="receipts-title"><ListChecks size={20} aria-hidden /> Consent receipts</h2>
              <button className={styles.button} disabled={busy} type="button" onClick={() => void run(async () => { setChain(await request<ChainCheck>(base + "/receipts/verification")); }, "Receipt verification finished.")}>Verify receipt chain</button>
            </div>
            <p className={styles.hint}>Company-scoped register of grants and withdrawals.</p>
            {chain && <p className={styles.receiptCheck} role="status">{chain.valid ? "Verified " + chain.checked + " receipt(s)." : "Verification failed at sequence " + chain.broken_at + "."}</p>}
            {data.receipts.length === 0 && <p className={styles.muted}>No receipts yet.</p>}
            <ul className={styles.rows}>
              {data.receipts.map((item) => <li className={styles.row} key={item.sequence}>
                <div><strong>{purposes[item.purpose] ?? item.purpose}</strong><p>Subject {item.subject_hint} · {stamp(item.occurred_at)}{item.notice_version === "demo-v1" && " · demo event"}</p></div>
                <span className={styles.status + " " + (item.granted ? styles.good : styles.warn)}>{item.granted ? "Granted" : "Withdrawn"}</span>
              </li>)}
            </ul>
          </section>}
          {actor.role === "customer" && actor.demo && !data.erasures.some((item) => item.approved_at) &&
            <section className={styles.panel} aria-labelledby="demo-receipts">
              <div className={styles.heading}><h2 id="demo-receipts"><ListChecks size={20} aria-hidden /> Demo consent events</h2></div>
              <p className={styles.hint}>Record a synthetic promo SMS decision in the receipt chain.</p>
              <div className={styles.foot}>
                {[true, false].map((granted) => <button key={String(granted)} className={styles.button} disabled={busy} type="button"
                  onClick={() => void run(() => request(base + "/receipts/demo", { method: "POST", body: JSON.stringify({ purpose: "promo_sms", granted }) }), granted ? "Demo grant recorded." : "Demo withdrawal recorded.")}>
                  {granted ? "Grant demo consent" : "Withdraw demo consent"}
                </button>)}
              </div>
            </section>}
          {actor.role !== "company_developer" && actor.role !== "system_admin" &&
            <ErasurePanel items={data.erasures} archive={data.archive} role={actor.role} busy={busy} run={run} />}
          {actor.role === "system_admin" && <p className="alert">Choose an officer, customer or developer role to use this workspace.</p>}
        </>
      )}
    </>
  );
}

export function StorageWorkspace() {
  const { actor, loading } = useSession();
  return (
    <>
      <header className="page-heading"><h1>Storage &amp; retention</h1><p>Monitor restricted backups, verify consent receipts, and review erasure requests.</p></header>
      {loading ? <p role="status">Checking your session…</p> : actor
        ? <StorageSession key={actor.actor_id + String(actor.company_id)} actor={actor} />
        : <p className="alert">Choose a demo role in the header to open the workspace.</p>}
    </>
  );
}
