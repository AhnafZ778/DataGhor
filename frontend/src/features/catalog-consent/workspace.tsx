"use client";

import Link from "next/link";
import { useState } from "react";

import { request } from "@/components/api";
import { Empty, Feedback, Panel, useAction, useRead } from "@/components/feature";
import { useSession } from "@/components/session";

const catalog = "/catalog-consent";
const categories = ["Public", "Internal", "Confidential", "Restricted"];
type Finding = { id: string; source: string; column_label: string; column_type: string; indicators: string[]; suggested_category: string; reviewed_category?: string };

function Scan({ officer }: { officer: boolean }) {
  const result = useRead<Finding[]>(catalog + "/findings", true);
  const action = useAction(result.reload);
  return <Panel title="Connected database scan">
    <div className="row-actions">
      <button className="data-button" disabled={action.busy} onClick={() => void action.run(
        () => request(catalog + "/scans", { method: "POST" }), "Scan finished.",
      )}>{action.busy ? "Scanning…" : "Scan connected database"}</button>
    </div>
    <Feedback error={result.error} loading={result.loading} />
    <Feedback {...action} />
    {!result.loading && result.data?.length === 0 && <Empty>Run a scan to see column classifications.</Empty>}
    {result.data && result.data.length > 0 && <div className="feature-list">
      {result.data.map((finding) => <FindingRow key={finding.id} finding={finding} officer={officer} reload={result.reload} />)}
    </div>}
  </Panel>;
}

function FindingRow({ finding, officer, reload }: { finding: Finding; officer: boolean; reload: () => void }) {
  const [category, setCategory] = useState(finding.reviewed_category ?? finding.suggested_category);
  const review = useAction(reload);
  return <article className="feature-row">
    <div className="row-actions"><h3>{finding.column_label}</h3>
      <span className="status-label">{finding.reviewed_category ?? finding.suggested_category}</span>
    </div>
    <p>{finding.source} · {finding.column_type} · {finding.reviewed_category ? "Reviewed" : "Suggested"}</p>
    {officer && <form className="row-actions" onSubmit={(event) => {
      event.preventDefault();
      void review.run(() => request(catalog + "/findings/" + finding.id,
        { method: "PUT", body: JSON.stringify({ category }) }), "Classification saved.");
    }}>
      <select aria-label={finding.column_label + " classification"} className="feature-select" value={category} onChange={(event) => setCategory(event.target.value)}>
        {categories.map((value) => <option key={value}>{value}</option>)}
      </select>
      <button className="data-button secondary" disabled={review.busy}>Save classification</button>
    </form>}
    <Feedback {...review} />
  </article>;
}

export default function CatalogWorkspace() {
  const { actor, loading } = useSession();
  const customer = actor?.role === "customer";
  const officer = actor?.role === "compliance_officer";
  const developer = actor?.role === "company_developer";
  return <>
    <header className="page-heading"><h1>Catalog & consent</h1>
      <p>Classify database columns, manage customer permissions, and review disputes.</p></header>
    <div className="feature-stack" key={actor?.actor_id}>
      {loading && <Feedback loading />}
      {!loading && !actor && <Panel title="Sign in to open this workspace"><div><Link href="/sign-in" className="data-link">Sign in</Link></div></Panel>}
      {(officer || developer) && <Scan officer={officer} />}
      {actor && !customer && !officer && !developer && <Empty>This workspace serves customers, compliance officers, and company developers.</Empty>}
    </div>
  </>;
}
