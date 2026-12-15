"use client";

import Link from "next/link";
import { useState } from "react";

import { dhakaTime, Feedback, Panel, useAction, useRead } from "@/components/feature";
import { useSession } from "@/components/session";
import { Corrections } from "@/features/partner-corrections/corrections";
import { Exports } from "@/features/secure-access/workspace";
import { ErasurePanel } from "@/features/storage-retention/erasure-panel";
import type { Erasure } from "@/features/storage-retention/types";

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

function CaseReview({ subject }: { subject: string }) {
  const trace = useRead<Observation>("/integration/review/" + subject + "/observation", true, subject, 3_000);
  const [selected, setSelected] = useState<Kind>();
  const data = trace.data;
  const pending = data?.requests.filter((row) => ["pending", "pending_review", "appealed", "proceeding_hold"].includes(row.status)) ?? [];
  const active = selected ?? pending[0]?.kind ?? "correction";
  return <>
    <Feedback error={trace.error} loading={trace.loading} />
    {data && !trace.error && <div className="feature-stack">
      <Panel title={data.source_reference ? "Storefront customer " + data.source_reference : "Selected customer"}>
        <p>Subject <code className="request-reference">{subject}</code> · {data.account === "erased" ? "Erased" : data.account === "frozen" ? "Frozen" : "Active"}</p>
        <p>Checked {dhakaTime(data.observed_at)} Dhaka time</p>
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

export function ReviewCustomer({ subject }: { subject: string }) {
  const { actor, loading, selectRole, demoEnabled } = useSession();
  const switching = useAction();
  return <>
    <header className="page-heading"><h1>Walkthrough review</h1><p>Decisions for the customer selected in Padma Market.</p></header>
    {loading && <Feedback loading />}
    {!loading && !subject && <Panel title="Choose a customer in Padma Market">
      <p>Open Review this customer from its live trace.</p>
    </Panel>}
    {!loading && !!subject && actor?.role !== "compliance_officer" && <Panel title="Open the reviewer session">
      <Feedback {...switching} />
      {demoEnabled ? <button type="button" className="data-button" disabled={switching.busy}
        onClick={() => void switching.run(() => selectRole("compliance_officer"))}>Continue as compliance reviewer</button>
        : <Link href="/sign-in" className="data-link">Sign in as compliance reviewer</Link>}
    </Panel>}
    {!!subject && actor?.role === "compliance_officer" && <CaseReview key={actor.actor_id + subject} subject={subject} />}
  </>;
}
