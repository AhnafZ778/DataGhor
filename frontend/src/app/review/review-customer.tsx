"use client";

import Link from "next/link";
import { useState } from "react";

import { dhakaTime, Feedback, Panel, useAction, useRead } from "@/components/feature";
import { useSession } from "@/components/session";
import { Corrections } from "@/features/partner-corrections/corrections";
import { Exports } from "@/features/secure-access/workspace";
import { ErasurePanel } from "@/features/storage-retention/erasure-panel";
import type { Erasure } from "@/features/storage-retention/types";

import { Journey, ShopLink } from "../journey";
import styles from "../journey.module.css";

const sections = { correction: "Corrections", export: "Exports", erasure: "Erasure" };
type Kind = keyof typeof sections;
type Observation = {
  account: "active" | "frozen" | "erased";
  source_reference: string | null;
  requests: { id: string; kind: Kind; status: string }[];
  observed_at: string;
};

function ErasureReview({ subject }: { subject: string }) {
  const result = useRead<Erasure[]>("/storage-retention/erasures?subject_id=" + subject, true, subject, 3_000);
  const action = useAction(result.reload);
  return <>
    <Feedback error={result.error} loading={result.loading} /><Feedback {...action} />
    {result.data && <ErasurePanel role="compliance_officer" items={result.data} archive={[]} scoped busy={action.busy} run={action.run} />}
  </>;
}

function CaseReview({ subject, initial }: { subject: string; initial?: Kind }) {
  const trace = useRead<Observation>("/integration/review/" + subject + "/observation", true, subject, 3_000);
  const [selected, setSelected] = useState<Kind | undefined>(initial);
  const data = trace.data;
  const pending = data?.requests.filter((row) => ["pending", "pending_review", "appealed", "proceeding_hold"].includes(row.status)) ?? [];
  const active = selected ?? pending[0]?.kind ?? "correction";
  const row = data?.requests.find(r=>r.kind===active);
  const waiting = !row || pending.some(r=>r.id===row.id);
  const blocked = row?.status === "refused";
  const resolved = ["approved","verified","ready"].includes(row?.status ?? "");
  const outcome = blocked ? "Request refused" : !row ? "No request" : waiting ? "Awaiting decision" :
    row.status === "verified" ? "Erasure verified" : resolved ? "Approved" : "In progress";
  return <>
    <Feedback error={trace.error} loading={trace.loading} />
    {data && !trace.error && <div className="feature-stack">
      <Panel title={data.source_reference ? "Storefront customer " + data.source_reference : "Selected customer"}>
        <Journey start={{title:"Padma Market", note: row ? sections[active] + " · " + row.id.slice(0,8) : "No request in this queue"}}
          check={{title:"DataGhor review", note:row?.status.replaceAll("_"," ") ?? "Waiting for a request"}}
          end={{title:outcome, note:resolved ? "Check the live map for updates" : "Account " + data.account}}
          status={blocked?"blocked":resolved?"approved":"waiting"}/>
        <div className="row-actions">
          <ShopLink reference={data.source_reference} step={active}/>
          <details><summary>Customer details</summary>
            <p>Subject <code className="request-reference">{subject}</code> · Account {data.account}</p>
            <p>Checked {dhakaTime(data.observed_at)} Dhaka time</p>
          </details>
        </div>
        <div className="row-actions" aria-label="Review queues">
          {(Object.keys(sections) as Kind[]).map((key) => {
            const count = pending.filter((row) => row.kind === key).length;
            return <button key={key} type="button" aria-pressed={active === key}
              className={"data-button" + (active === key ? "" : " secondary")} onClick={() => setSelected(key)}>
              {sections[key]}{count > 0 ? " · " + count : ""}
            </button>;
          })}
        </div>
      </Panel>
      <div className="feature-stack" onFocusCapture={() => setSelected(active)}>
        {active === "correction" && <Corrections customer={false} subject={subject} />}
        {active === "export" && <Exports customer={false} subject={subject} />}
        {active === "erasure" && <ErasureReview subject={subject} />}
      </div>
    </div>}
  </>;
}

export function ReviewCustomer({ subject, initial }: { subject: string; initial?: Kind }) {
  const { actor, loading, selectRole, demoEnabled } = useSession();
  const switching = useAction();
  return <>
    <header className={styles.review}><h1>Walkthrough review</h1><p>Decide here. Follow the result on the live map in Padma Market.</p></header>
    {loading && <Feedback loading />}
    {!loading && !subject && <Panel title="Choose a customer in Padma Market">
      <p>Open Review this customer from its live trace.</p><ShopLink/>
    </Panel>}
    {!loading && !!subject && actor?.role !== "compliance_officer" && <Panel title="Open the reviewer session">
      <Feedback {...switching} />
      {demoEnabled ? <button type="button" className="data-button" disabled={switching.busy}
        onClick={() => void switching.run(() => selectRole("compliance_officer"))}>Continue as compliance reviewer</button>
        : <Link href="/sign-in" className="data-link">Sign in as compliance reviewer</Link>}
    </Panel>}
    {!!subject && actor?.role === "compliance_officer" && <CaseReview key={actor.actor_id + subject + initial} subject={subject} initial={initial} />}
  </>;
}
