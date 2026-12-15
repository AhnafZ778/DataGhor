"use client";
// Owner: Ahnaf Zakaria

import { Database } from "lucide-react";
import Link from "next/link";
import { useState, type FormEvent } from "react";

import { request } from "@/components/api";

import styles from "./styles.module.css";
import type { RecordItem, Subject } from "./types";

type Run = (task: () => Promise<unknown>, message: string) => Promise<boolean>;

export function stamp(value: string) {
  return new Intl.DateTimeFormat("en-BD", { dateStyle: "medium", timeStyle: "short", timeZone: "Asia/Dhaka" }).format(new Date(value));
}

export function Badge({ status }: { status: string }) {
  const labels: Record<string, string> = {
    synced: "Synced with Dhaka", pending: "Pending", failed: "Failed", processing: "Processing",
    refused: "Refused", pending_review: "Pending review", retry_needed: "Retry scheduled",
    awaiting_partners: "Awaiting confirmations", proceeding_hold: "Proceeding hold", verified: "Verified", superseded: "Superseded",
  };
  const tone = status === "synced" || status === "verified" ? styles.good
    : status === "failed" || status === "refused" || status === "retry_needed" ? styles.bad : styles.warn;
  return <span className={styles.status + " " + tone}>{labels[status] ?? status}</span>;
}

export function RecordPanel({ records, subjects, busy, run }: {
  records: RecordItem[]; subjects: Subject[]; busy: boolean; run: Run;
}) {
  const [editing, setEditing] = useState<RecordItem | null>(null);
  const [adding, setAdding] = useState(false);

  async function save(event: FormEvent<HTMLFormElement>) {
    event.preventDefault();
    const values = new FormData(event.currentTarget);
    const fields = { [String(values.get("field") ?? "sample")]: { kind: "restricted", value: values.get("value") } };
    const body = editing
      ? { label: values.get("label"), fields, version: editing.version }
      : { label: values.get("label"), fields, subject_id: values.get("subject") };
    const accepted = await run(() => request(
      "/storage-retention/records" + (editing ? "/" + editing.id : ""),
      { method: editing ? "PUT" : "POST", body: JSON.stringify(body) },
    ), "Restricted record queued for Dhaka.");
    if (accepted) { setEditing(null); setAdding(false); }
  }

  return (
    <section className={styles.panel} aria-labelledby="backup-title">
      <div className={styles.heading}>
        <h2 id="backup-title"><Database size={20} aria-hidden /> Dhaka backup</h2>
        {subjects.length > 0 && <button className={styles.button} type="button" onClick={() => { setAdding(!adding); setEditing(null); }}>Add a record</button>}
      </div>
      <p className={styles.hint}>Restricted fields are encrypted before this local Dhaka stand-in acknowledges the write. <Link href="/secure-access" className={styles.vaultLink}>Open the token vault</Link>.</p>
      {(adding || editing) && (
        <form className={styles.form} key={editing?.id ?? "new"} onSubmit={(event) => void save(event)}>
          <div className={styles.fields}>
            <label>Record label<input name="label" maxLength={80} defaultValue={editing?.label ?? ""} required /></label>
            {!editing && <label>Subject<select name="subject" required>{subjects.map((subject) => <option key={subject.id} value={subject.id}>{subject.label}</option>)}</select></label>}
            {editing && <label>Field to update<select name="field">{editing.field_names.map((field) => <option key={field}>{field}</option>)}</select></label>}

            <label>{editing ? "Replacement sample value" : "Synthetic sample value"}<input name="value" maxLength={300} required /></label>
          </div>
          <div className={styles.foot}>
            <button disabled={busy} className={styles.button + " " + styles.primary} type="submit">{editing ? "Queue update" : "Queue backup"}</button>
            <button className={styles.button} type="button" onClick={() => { setAdding(false); setEditing(null); }}>Cancel</button>
          </div>
        </form>
      )}
      {records.length === 0 && <p className={styles.muted}>No linked records yet.</p>}
      <ul className={styles.rows}>
        {records.map((record) => (
          <li className={styles.row} key={record.id}>
            <div>
              <strong>{record.label}</strong>
              <p>Version {record.version} · {record.field_count} protected {record.field_count === 1 ? "field" : "fields"}{record.synced_at && " · " + stamp(record.synced_at)}</p>
            </div>
            <Badge status={record.status} />
            <div className={styles.foot}>
              {record.status === "failed" && <button className={styles.button} disabled={busy} type="button" onClick={() => void run(() => request("/storage-retention/records/" + record.id + "/retry", { method: "POST" }), "Backup retry queued.")}>Retry</button>}
              <button className={styles.button} disabled={!subjects.some((subject) => subject.id === record.subject_id)} type="button" onClick={() => { setEditing(record); setAdding(false); }}>Update</button>
            </div>
          </li>
        ))}
      </ul>
    </section>
  );
}
