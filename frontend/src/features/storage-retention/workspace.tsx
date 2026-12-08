"use client";

import { useEffect, useRef, useState } from "react";

import { request } from "@/components/api";
import { useSession, type Actor } from "@/components/session";

import { RecordPanel } from "./record-panel";
import styles from "./styles.module.css";
import type { RecordItem, Subject } from "./types";

const base = "/storage-retention";
type Snapshot = { records: RecordItem[]; subjects: Subject[] };

async function snapshot(role: Actor["role"]): Promise<Snapshot> {
  const canReadStorage = role === "compliance_officer" || role === "company_developer";
  const [records, subjects] = await Promise.all([
    canReadStorage ? request<RecordItem[]>(base + "/records") : [],
    canReadStorage ? request<Subject[]>(base + "/subjects") : [],
  ]);
  return { records, subjects };
}

function StorageSession({ actor }: { actor: Actor }) {
  const [data, setData] = useState<Snapshot | null>(null);
  const [error, setError] = useState("");
  const [refreshError, setRefreshError] = useState("");
  const revision = useRef(0);
  const [message, setMessage] = useState("");
  const [busy, setBusy] = useState(false);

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
          </div>}
          {(actor.role === "company_developer" || actor.role === "compliance_officer") &&
            <RecordPanel records={data.records} subjects={data.subjects} busy={busy} run={run} />}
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
