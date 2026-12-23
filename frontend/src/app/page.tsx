"use client";

import { Activity as ActivityIcon, ArrowRight, CircleAlert, Database, KeyRound, Layers3, ShieldCheck, Waypoints } from "lucide-react";
import Link from "next/link";
import { Suspense, useEffect, useState } from "react";
import { useSearchParams } from "next/navigation";

import { request } from "@/components/api";
import { dhakaTime } from "@/components/feature";
import { roles, useSession, type Role } from "@/components/session";

import { ShopLink } from "./journey";
import { Connection } from "./connection";
import { Protection } from "./protection";
import styles from "./overview.module.css";

type Metric = { label: string; count: number; href: string };
type Activity = { label: string; outcome: string; tone: "good" | "attention"; occurred_at: string; href: string | null; reference: string | null };
export type Snapshot = {
  company: string | null;
  metrics: Metric[];
  attention: Metric[];
  activity: Activity[];
  updated_at: string;
};

const metricIcons: Record<string, typeof Database> = {
  "/storage-retention": Database, "/secure-access": KeyRound, "/catalog-consent": Layers3, "/partner-corrections": Waypoints,
};
const formatCount = new Intl.NumberFormat("en-BD");

function Dashboard({ role }: { role: Role }) {
  const {pairing} = useSession();
  const presentation = pairing && role === "company_developer";
  const [snapshot, setSnapshot] = useState<Snapshot>();
  const [error, setError] = useState("");

  useEffect(() => {
    if (presentation) return;
    const controller = new AbortController();
    let nextRefresh: ReturnType<typeof setTimeout>;

    async function refresh() {
      try {
        const next = await request<Snapshot>("/overview", { signal: controller.signal });
        if (controller.signal.aborted) return;
        setSnapshot(next);
        setError("");
      } catch (err) {
        if (controller.signal.aborted) return;
        setError(err instanceof Error ? err.message : "The overview could not refresh.");
      }
      nextRefresh = setTimeout(() => void refresh(), 5_000);
    }

    void refresh();
    return () => {
      controller.abort();
      clearTimeout(nextRefresh);
    };
  }, [presentation]);

  const operator = role === "company_developer" || role === "compliance_officer";
  const reviewsWork = role !== "customer";
  return <>
    {presentation ? <Connection showOverview={setSnapshot}/> : <header className={styles.heading}>
      <div className={styles.headline}>
        <p className={styles.context}>{snapshot?.company ? snapshot.company + " · " : ""}{roles[role]}</p>
        <h1>Data protection overview</h1>
        <div className="row-actions">
          {operator && <ShopLink/>}
          {role === "company_developer" && <Link className="data-link" href="/secure-access">
            <KeyRound size={17} aria-hidden /> API keys
          </Link>}
          {operator && <Link className="data-link secondary" href="/references">Control references <ArrowRight size={15} aria-hidden /></Link>}
        </div>
      </div>
      <div className={styles.instrument}>
        {operator && <div className={styles.signal} data-delayed={Boolean(error)}>
          <ActivityIcon size={23} aria-hidden />
          <div>
            <strong>{error ? "Feed delayed" : snapshot ? "Live activity" : "Loading activity"}</strong>
            {snapshot && <p>Updated <time dateTime={snapshot.updated_at}>{dhakaTime(snapshot.updated_at)}</time> Dhaka time</p>}
          </div>
        </div>}
      </div>
    </header>}
    {!presentation && error && <p className="alert error" role="alert">{error}{snapshot ? " Showing the last successful update." : ""}</p>}
    {!presentation && !snapshot && !error && <p role="status">Loading activity…</p>}
    {snapshot && <>
      <section className={styles.metrics} aria-label="Current status">
        {snapshot.metrics.map((metric) => {
          const Icon = metricIcons[metric.href] ?? ShieldCheck;
          return <Link key={metric.label} href={metric.href} className={styles.metric}>
            <span className={styles.metricIcon}><Icon size={19} aria-hidden /></span>
            <ArrowRight size={17} className={styles.metricArrow} aria-hidden />
            <strong>{formatCount.format(metric.count)}</strong>
            <span className={styles.metricLabel}>{metric.label}</span>
          </Link>;
        })}
      </section>
      {reviewsWork && <div className={styles.columns} data-activity={operator}>
        {operator && <section className="feature-panel" aria-labelledby="overview-activity">
          <h2 id="overview-activity"><ActivityIcon size={19} aria-hidden /> Activity</h2>
          {snapshot.activity.length === 0 ? <p>No recent activity.</p> :
            <ul className={styles.list}>{snapshot.activity.map((entry, index) => (
              <li className={styles.activity} data-tone={entry.tone} key={entry.occurred_at + index}>
                <div>{entry.href ? <a href={entry.href}><strong>{entry.label}</strong></a> : <strong>{entry.label}</strong>}
                  <time dateTime={entry.occurred_at}>{dhakaTime(entry.occurred_at)}</time>
                  {entry.reference && <small className={styles.reference} title={entry.reference}>{entry.reference.startsWith("Receipt") ? entry.reference : entry.reference.slice(0, 8)}</small>}
                </div>
                <span className={styles.outcome} data-tone={entry.tone}>{entry.outcome}</span>
              </li>
            ))}</ul>}
        </section>}
        <section className="feature-panel" aria-labelledby="overview-attention">
          <h2 id="overview-attention"><CircleAlert size={18} aria-hidden /> Needs attention</h2>
          {snapshot.attention.length === 0 ? <p>No items need attention.</p> :
            <ul className={styles.list}>{snapshot.attention.map((metric) => <li key={metric.label}>
              <Link href={metric.href} className={styles.attention}>
                <span>{metric.label}</span><strong>{formatCount.format(metric.count)}</strong>
                <ArrowRight size={16} aria-hidden />
              </Link>
            </li>)}</ul>}
        </section>
      </div>}
      {operator && <Protection reviewer={role === "compliance_officer"} initial="" />}
    </>}

  </>;
}

export default function Overview() {
  return <Suspense fallback={<p role="status">Loading workspace…</p>}><OverviewContent/></Suspense>;
}

function OverviewContent() {
  const { actor, loading, demoEnabled, pairing, selectRole } = useSession();
  const [switching,setSwitching] = useState(false);
  const [failed,setFailed] = useState(false);
  const params = useSearchParams();
  const caseId = params.get("case")?.toLowerCase() ?? "";
  if ((caseId || params.get("view")==="requests") && (actor?.role === "compliance_officer" || actor?.role === "company_developer")) {
    return <div className={styles.focused}>
      <header><h1>{caseId ? "Request trace" : "Request history"}</h1><Link className="data-link secondary" href="/">Back to overview</Link></header>
      <Protection key={actor.actor_id + caseId} reviewer={actor.role==="compliance_officer"} initial={caseId}/>
    </div>;
  }
  if (actor) return <Dashboard key={actor.actor_id + ":" + actor.subject_id} role={actor.role} />;
  return <header className={styles.heading}>
    <div className={styles.headline}>
      <h1>Data protection overview</h1>
      {loading ? <p role="status">Loading workspace…</p> : <>
        <p>Sign in to see your protection status, requests, and API activity.</p>
        <div className="row-actions">
          {demoEnabled && <button className="data-button" disabled={switching} onClick={async()=>{
            setFailed(false);
            setSwitching(true);
            try { await selectRole(pairing ? "company_developer" : "compliance_officer"); }
            catch { setFailed(true); }
            finally { setSwitching(false); }
          }}>{pairing ? "Continue as company admin" : "Continue as compliance reviewer"}</button>}
          <Link href="/sign-in" className="data-link secondary">Sign in or register</Link>
          <ShopLink/>
        </div>
        {failed && <p role="alert">Could not open the demo session. Please try again.</p>}
      </>}
    </div>
    <div className={styles.instrument} aria-hidden="true" />
  </header>;
}
