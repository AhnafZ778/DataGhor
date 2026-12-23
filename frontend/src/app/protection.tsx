"use client";

import { KeyRound, Mail, ShieldCheck } from "lucide-react";
import { useEffect, useRef, useState, useSyncExternalStore } from "react";

import { request } from "@/components/api";
import { Journey } from "./journey";
import { sources } from "@/components/legal-sources";
import { dhakaTime, Feedback, Field, useAction, useRead } from "@/components/feature";
import styles from "./protection.module.css";

type Check = "passed" | "blocked" | "not_checked";
type Review = {
  id: string; created_at: string; status: string; key_id: string | null; partner_id: string | null;
  decision: {
    route?: string; consent?: string; receipt?: number; reason?: string; nature?: string; source?: string; count: number | null; released: string;
    fields: string[]; destination?: string; policy?: string; limit?: number; purpose?: string;
    mask_name?: boolean; occurred_at?: string;
    checks?: { partner: Check; consent: Check };
    bulk_attempt?: number; bulk_limit?: number; staff_key_paused?: boolean; staff_key_revoked?: boolean;
  };
  can_reactivate?: boolean;
  current_staff_key?: {state: "active" | "paused" | "revoked"; blocks: number | null; limit: number};
  alert?: { status: "pending" | "local" | "accepted" | "failed" | "disabled"; attempts: number;
    accepted_at: string | null; inbox?: string; failure?:string; retry?:boolean; expired?:boolean };
  assessment?: { category: string; designation?: string; caps_bdt: Record<string, number>;
    review_needed: boolean; repeat_review: boolean; reported_repeat: boolean; prior_rights_cases: number } | null;
  events: { at: string; action: string; actor: string }[];
  notice: { nature: string; company_contact: string; estimated_people: number | null;
    mitigation: string; filing_reference?: string } | null;
};
type Feed = {
  routes: { source: string; partner_id: string; modes: string[] }[];
  rows: Review[]; more: boolean;
  keys: { id: string; hint: string }[];
  sources: { scoped: boolean; source: string; protected: number; linked: number }[];
  partners: { scoped: boolean; name: string; id: string; state: string }[];
};

const base = "/protection";
const natures = ["Unauthorized access", "Unintended disclosure", "Loss or alteration"];
const categories = ["name", "address", "national_id", "phone", "email", "customer_reference"];
const actions = ["Investigation ongoing", "Access suspended", "Recipient contacted", "Data recovered", "Removal confirmed"];
const label = (value: string) => value.replaceAll("_", " ");

function download(id: string, name: string, data: unknown) {
  const url = URL.createObjectURL(new Blob([JSON.stringify(data, null, 2)], { type: "application/json" }));
  const link = document.createElement("a");
  link.href = url;
  link.download = name + "-" + id + ".json";
  link.click();
  setTimeout(() => URL.revokeObjectURL(url), 1000);
}

function BulkBlock({row}: {row: Review}) {
  const {decision, alert} = row;
  if (!decision.bulk_attempt) return null;
  if (decision.staff_key_paused && !row.can_reactivate) {
    return <p>Original request · Block {decision.bulk_attempt} of {decision.bulk_limit}. No records were released.</p>;
  }
  const message = alert && {
    pending: alert.attempts ? "Email delayed. DataGhor will retry." : "Administrator email queued…",
    local: "Administrator email received in the local demo inbox.",
    accepted: "Resend accepted the email. Check the administrator’s inbox for delivery.",
    failed: alert.failure || "Email failed. Check the administrator email settings and retry.",
    disabled: "Administrator email is off for this connection.",
  }[alert.status];
  return <div className={styles.block} role="status">
    <div><KeyRound size={19} aria-hidden/><strong>Bulk export blocked · {decision.bulk_attempt} of {decision.bulk_limit}</strong>
      {row.can_reactivate && <b>Staff key paused</b>}
      {decision.staff_key_revoked && <b>Staff API key revoked</b>}</div>
    {alert && <div><Mail size={19} aria-hidden/><span>{message} {alert.accepted_at && dhakaTime(alert.accepted_at)}</span>
      {alert.inbox && <a className="data-link secondary" target="_blank" rel="noreferrer" href={alert.inbox}>Open demo inbox ↗</a>}
    </div>}
  </div>;
}

function watchLink(change: () => void) {
  window.addEventListener("hashchange",change);
  return () => window.removeEventListener("hashchange",change);
}

function recoveryLink() {
  const url = new URL(window.location.href);
  const proof = new URLSearchParams(url.hash.slice(1)).get("restore");
  return proof && /^[a-f0-9]{64}$/.test(proof) ? url.searchParams.get("case")+"."+proof : "";
}

function Restore({row, reviewer, reload}: {row: Review; reviewer: boolean; reload: () => void}) {
  const [issue, setIssue] = useState("");
  const attempted = useRef("");
  const resend = useAction(reload);
  const link = useSyncExternalStore(watchLink, recoveryLink, () => "");
  const proof = link.startsWith(row.id+".") ? link.slice(row.id.length+1) : "";
  const ready = !reviewer && !!row.can_reactivate && !!proof && !row.alert?.expired &&
    ["accepted","local"].includes(row.alert?.status ?? "");
  useEffect(() => {
    if (!ready) return;
    function activate() {
      if (document.visibilityState !== "visible" || window.top !== window || attempted.current === proof) return;
      attempted.current = proof;
      // A mail preview or GET alone cannot change access. The signed-in tab sends the proof.
      window.history.replaceState(window.history.state,"",window.location.pathname+window.location.search+"#protection");
      void request(base+"/reviews/"+row.id+"/reactivate",{method:"POST",body:JSON.stringify({proof})})
        .then(reload).catch((e: Error)=>setIssue(e.message));
    }
    document.addEventListener("visibilitychange",activate);
    activate();
    return ()=>document.removeEventListener("visibilitychange",activate);
  },[ready,proof,row.id,reload]);
  if (!row.decision.staff_key_paused) return null;
  if (!row.can_reactivate) {
    const key = row.current_staff_key;
    if (key?.state === "active") return <div role="status" className={styles.restored}>
      <ShieldCheck size={22} aria-hidden/>
      <strong>Staff key active</strong>
      <span>Blocked attempts · {key.blocks} of {key.limit}</span>
    </div>;
    return <p role="status">{key?.state === "paused" ? "A newer case paused this key. Open the latest administrator email." :
      key?.state === "revoked" ? "This staff key has been revoked." : "This case no longer controls the key."}</p>;
  }
  if (reviewer) return <p>Only the company admin can use the link in the warning email.</p>;
  if (ready && !issue) return <p role="status">Verifying the email link and reactivating your key…</p>;
  return <div className={styles.restore}>
    <p>{row.alert?.expired ? "This email link expired. Request a new one." :
      "Click Reactivate key in the latest administrator email on this computer. The button works once for 30 minutes."}</p>
    {row.alert?.retry && <button className="data-button secondary" disabled={resend.busy}
      onClick={()=>void resend.run(()=>request(base+"/reviews/"+row.id+"/resend",{method:"POST"}),"New email requested.")}>
      {resend.busy ? "Requesting…" : "Resend email"}</button>}
    <Feedback error={resend.error || (resend.message ? "" : issue)} message={resend.message}/>
  </div>;
}

const outcomes: Record<Check, string> = { passed: "Passed", blocked: "Blocked", not_checked: "Not checked" };

// Two separate decisions. A partner refusal stops the request before consent is checked.
function Checks({ checks, reason }: { checks: { partner: Check; consent: Check }; reason: string }) {
  const parts = [
    { key: "partner", title: "Partner sharing check", covers: "API key, source, recipient, fields and record limit" },
    { key: "consent", title: "Customer consent check", covers: "Every customer’s permission for this purpose" },
  ] as const;
  return <div className={styles.checks}>
    {parts.map(part => <section key={part.key} data-state={checks[part.key]} aria-label={part.title}>
      <strong>{part.title}</strong>
      <span>{outcomes[checks[part.key]]}{checks[part.key] === "blocked" && " · " + reason}</span>
      <small>{part.covers}</small>
    </section>)}
  </div>;
}

function Case({ row, reviewer, reload, destination, selected, keyActive }: {
  row: Review; reviewer: boolean; reload: () => void; destination?: string; selected: boolean; keyActive: boolean;
}) {
  const action = useAction(reload);
  const { decision, assessment } = row;
  const route = decision.nature ? "Reported incident" : decision.route === "sms" ? "SMS" :
    decision.route === "courier" ? "Courier" : "Staff export";
  const reason = decision.reason === "approved" ? "Consent verified" : label(decision.reason ?? decision.nature ?? "Delivered to partner inbox");
  const active = reviewer && ["open", "draft"].includes(row.status);
  function respond(operation: string, extra = {}) {
    void action.run(() => request(base + "/reviews/" + row.id, {
      method: "POST", body: JSON.stringify({ action: operation, ...extra }),
    }), "Case updated.");
  }
  return <details className="feature-row" open={selected || undefined}>
    <summary>{route} · {row.status} · {decision.staff_key_revoked ? "Staff key revoked" : reason} · {dhakaTime(row.created_at)}</summary>
    <BulkBlock row={row}/>
    <Restore row={row} reviewer={reviewer} reload={reload}/>
    {!decision.nature && <Journey
      start={{title:decision.source ?? route, note:route + " · " + (decision.count ?? "Unknown") + " requested"}}
      check={{title:"DataGhor", note:reason}}
      end={{title:destination ?? (decision.destination==="external"?"External destination":"Recipient"),
        note:decision.released==="yes" ? "Released to inbox" : decision.released==="no" ? "No fields released" : "Release unconfirmed"}}
      status={decision.released==="yes"?"approved":decision.released==="no"?"blocked":"waiting"}/>}
    {decision.checks && <Checks checks={decision.checks} reason={reason}/>}
    <p>Request <code>{row.id}</code></p>
    {decision.nature && <p>Reported incident · {decision.count ?? "Unknown"} records · Released {decision.released}</p>}
    <p><strong>{decision.released === "yes" ? "Released fields" : "Requested fields"}</strong> · {decision.fields.map(label).join(", ")} {decision.policy && <> · {label(decision.purpose ?? "")} · {decision.policy}{decision.limit && <> · Limit {decision.limit}</>}{decision.mask_name && " · Name masking enabled"}</>}</p>
    {decision.consent && <p>Consent {decision.consent}{decision.receipt && <> · Receipt {decision.receipt}</>}</p>}
    {row.key_id && <p>Service key ID <code>{row.key_id}</code></p>}
    {decision.occurred_at && <p>Occurred {dhakaTime(decision.occurred_at)}</p>}
    <ol>{row.events.map((event, index) => <li key={index}>{dhakaTime(event.at)} · {label(event.action)}</li>)}</ol>
    <div className="row-actions">
      <button className="data-button secondary" onClick={() => download(row.id, "timeline", {
        id: row.id, status: row.status, decision, assessment, events: row.events, created_at: row.created_at,
        email: row.alert && {status: row.alert.status, accepted_at: row.alert.accepted_at},
      })}>Download redacted timeline</button>
      {active && row.key_id && keyActive &&
        <button className="data-button danger" disabled={action.busy} onClick={() => {
          if (confirm("Revoke this service key? Future requests with it will be denied.")) respond("revoke");
        }}>Revoke service key</button>}
      {active && row.partner_id &&
        <button className="data-button danger" disabled={action.busy} onClick={() => {
          if (confirm("Pause sharing with this partner for the entire company?")) respond("pause");
        }}>Pause partner</button>}
      {active && row.status === "open" && <button className="data-button secondary" disabled={action.busy}
        onClick={() => respond("close")}>Close without filing a notice</button>}
    </div>
    {(active || assessment) && <details>
      <summary>Statutory fine caps{assessment?.review_needed ? " · Review needed" : ""}</summary>
      {assessment && <div aria-live="polite">
        <p>Officer classification · {assessment.category === "both" ? "Rights and safeguards" : label(assessment.category)}
          {assessment.designation && " · " + assessment.designation + " designation"}</p>
        {Object.entries(assessment.caps_bdt).map(([section, amount]) =>
          <p key={section}><strong>§{section} · BDT {amount / 100000} lakh maximum</strong> · {section === "32" ? "Rights violation" : "Safeguards failure"}</p>)}
        {assessment.review_needed && <p>Review needed. Confirm the category and, for rights cases, the fiduciary designation.</p>}
        {assessment.repeat_review && <p>Review possible repeat rights violation separately under §32(3). Other classified cases at review time · {assessment.prior_rights_cases}.</p>}
      </div>}
      {active && <form className="data-form" onSubmit={event => {
        event.preventDefault();
        const values = new FormData(event.currentTarget);
        respond("assess", { category: values.get("category"), designation: values.get("designation"), repeated: values.has("repeat") });
      }}>
        <Field label="Violation category"><select name="category" defaultValue={assessment?.category ?? "unknown"}>
          <option value="unknown">Needs review</option><option value="rights">Rights violation</option>
          <option value="safeguards">Safeguards failure</option><option value="both">Both categories</option>
        </select></Field>
        <Field label="Fiduciary designation for rights cases"><select name="designation" defaultValue={assessment?.designation ?? "unknown"}>
          <option value="unknown">Unknown</option><option value="ordinary">Ordinary fiduciary or processor</option>
          <option value="significant">Designated significant fiduciary</option>
        </select></Field>
        <label><input type="checkbox" name="repeat" defaultChecked={assessment?.reported_repeat} /> Prior rights violation reported</label>
        <button className="data-button" disabled={action.busy}>Save assessment</button>
      </form>}
      <p>A blocked request alone does not establish a violation. The Authority weighs severity, harm and response under <a href={sources.fines}>PDPA §§32–34</a>. Check Gazette commencement under <a href={sources.commencement}>§1(3)</a>.</p>
    </details>}
    {active && row.status === "open" && <details>
      <summary>Assess a confirmed breach</summary>
      <form className="data-form" onSubmit={event => {
        event.preventDefault();
        const data = new FormData(event.currentTarget);
        respond("draft", { nature: data.get("nature"), mitigation: data.get("mitigation"), affected: data.get("affected") || null });
      }}>
        <p>Review the draft and file externally if required under <a href={sources.breach}>PDPA §20</a>.</p>
        <Field label="Nature of breach"><select name="nature" defaultValue={decision.nature}>{natures.map(n => <option key={n}>{n}</option>)}</select></Field>
        <Field label="Estimated people affected, if known"><input type="number" name="affected" min="0" /></Field>
        <Field label="Response"><select name="mitigation">{actions.map(n => <option key={n}>{n}</option>)}</select></Field>
        <label><input type="checkbox" required /> I assessed a breach likely to cause significant harm.</label>
        <button className="data-button" disabled={action.busy}>Prepare notice</button>
      </form>
    </details>}
    {row.notice && <>
      <p>{row.notice.nature} · {row.notice.estimated_people ?? "Unknown number of"} people · {row.notice.mitigation} · {row.notice.company_contact}</p>
      <div className="row-actions">
        <button className="data-button secondary" onClick={() => download(row.id, "notice", row.notice)}>Download notice</button>
        {row.notice.filing_reference && <strong>Filing reference {row.notice.filing_reference}</strong>}
      </div>
      {active && <form className="data-form" onSubmit={event => {
        event.preventDefault();
        respond("file", { reference: new FormData(event.currentTarget).get("reference") });
      }}>
        <Field label="Authority reference after external filing"><input name="reference" required maxLength={80} /></Field>
        <button className="data-button" disabled={action.busy}>Record filing</button>
      </form>}
    </>}
    <Feedback {...action} />
  </details>;
}

export function Protection({ reviewer, initial }: { reviewer: boolean; initial: string }) {
  const [query, setQuery] = useState(initial);
  const [offset, setOffset] = useState(0);
  const [pending, setPending] = useState(false);
  const [expanded,setExpanded] = useState(false);
  const feed = useRead<Feed>(base + "/reviews?offset=" + offset + (query ? "&request_id=" + encodeURIComponent(query) : pending ? "&pending=true" : ""), true, undefined, 5000);
  const report = useAction(feed.reload);
  const data = feed.data;
  const selected = query && data?.rows.find(row=>row.id===query);
  if (!expanded && selected && selected.decision.staff_key_paused) {
    const d = selected.decision;
    const resolved = selected.can_reactivate === false;
    return <section id="protection" className="feature-panel" style={{overflowWrap:"anywhere",marginTop:"var(--space)"}}>
      <h2><ShieldCheck size={19} aria-hidden/> {resolved ? "Staff key status" : "Staff export alert"}</h2>
      <Feedback error={feed.error}/>
      {!resolved && <>
      <Journey start={{title:d.source ?? "Staff",note:(d.count ?? 0).toLocaleString("en")+" records requested"}}
        check={{title:"DataGhor",note:d.reason ?? "Blocked"}}
        end={{title:"Destination",note:"No records released"}} status="blocked"/>
      <BulkBlock row={selected}/>
      </>}
      <Restore row={selected} reviewer={reviewer} reload={feed.reload}/>
      {resolved && selected.current_staff_key?.state === "active" && <p>
        {selected.current_staff_key.blocks === 0 ? "The counter has reset. " : ""}
        You can use the key again. Unauthorized exports are still blocked.
      </p>}
      <div className="row-actions"><span>Case ID <code>{selected.id}</code></span>
        <button className="data-button secondary" onClick={()=>setExpanded(true)}>Full case details</button>
      </div>
    </section>;
  }
  return <section id="protection" className="feature-panel" style={{ overflowWrap: "anywhere", scrollMarginTop: 90, marginTop: "var(--space)" }}>
    <h2><ShieldCheck size={19} aria-hidden /> Disclosure gateway & incidents</h2>
    <Feedback error={feed.error || report.error} message={report.message} loading={feed.loading} />
    <div className="row-actions">
      <form className="row-actions" onSubmit={event => {
        event.preventDefault();
        setOffset(0);
        setQuery(String(new FormData(event.currentTarget).get("id")).trim().toLowerCase());
      }}>
        <input className="feature-select" style={{ width: "min(100%, 22rem)" }} name="id" placeholder="Request ID" aria-label="Request ID" defaultValue={query} />
        <button className="data-button secondary">Find request</button>
        {!query && <button type="button" className="data-button secondary" aria-pressed={pending}
          onClick={() => { setPending(!pending); setOffset(0); }}>{pending ? "Show all requests" : "Open cases"}</button>}
        {query && <button type="button" className="data-button secondary" onClick={event => {
          const input = event.currentTarget.form?.elements.namedItem("id");
          if (input instanceof HTMLInputElement) input.value = "";
          setOffset(0);
          setPending(false);
          setQuery("");
          const url = new URL(window.location.href);
          if (url.searchParams.has("case")) url.searchParams.set("view", "requests");
          url.searchParams.delete("case");
          window.history.replaceState(null, "", url);
        }}>All requests</button>}
      </form>
    </div>
    {data && <details>
      <summary>Coverage · Sources ({data.sources.length}) · Partners ({data.partners.length})</summary>
      <p>Enforcement covers requests routed through DataGhor. Direct access to the source is outside this view.</p>
      {data.routes.map(r => <p key={r.source + r.partner_id}><strong>{r.source} → {data.partners.find(p => p.id === r.partner_id)?.name ?? "Unknown partner"}</strong> · {r.modes.map(m => m === "sms" ? "SMS" : m).join(", ")}</p>)}
      {data.sources.map(s => <p key={s.source}>{s.source} · {s.protected} of {s.linked} customer links have a protected record · {s.scoped ? "Scoped route" : "No scoped route"}</p>)}
      {data.partners.map(p => <p key={p.id}>{p.name} · {p.state} · {p.scoped ? "Scoped route" : "No scoped route"}</p>)}
    </details>}
    {reviewer && <details>
      <summary>Record a reported incident</summary>
      <form className="data-form" onSubmit={event => {
        event.preventDefault();
        const form = event.currentTarget;
        const values = new FormData(form);
        const body = {
          request_id: crypto.randomUUID(), nature: values.get("nature"), fields: values.getAll("fields"),
          occurred_at: new Date(String(values.get("time"))).toISOString(), count: values.get("count") || null,
          released: values.get("released"), partner_id: values.get("partner") || null, service_id: values.get("service") || null,
        };
        void report.run(async () => {
          await request(base + "/reports", { method: "POST", body: JSON.stringify(body) });
          form.reset();
          setPending(false);
          setQuery("");
          setOffset(0);
        }, "Incident recorded.");
      }}>
        <Field label="Incident type"><select name="nature">{natures.map(n => <option key={n}>{n}</option>)}</select></Field>
        <Field label="When it happened (local time)"><input type="datetime-local" name="time" required /></Field>
        <Field label="Service key"><select name="service"><option value="">Unknown or unrelated</option>{data?.keys.map(k => <option key={k.id} value={k.id}>…{k.hint}</option>)}</select></Field>
        <Field label="Partner"><select name="partner"><option value="">Unknown or internal</option>{data?.partners.map(p => <option key={p.id} value={p.id}>{p.name}</option>)}</select></Field>
        <fieldset><legend>Data categories</legend><div className="row-actions">{categories.map(c => <label key={c}><input type="checkbox" name="fields" value={c} /> {label(c)}</label>)}</div></fieldset>
        <Field label="Records affected, if known"><input type="number" name="count" min="0" /></Field>
        <Field label="Data released"><select name="released"><option>unknown</option><option>yes</option><option>no</option></select></Field>
        <button className="data-button" disabled={report.busy}>Record incident</button>
      </form>
    </details>}
    {data?.rows.length === 0 && <p>{query ? "No matching request." : pending ? "No open cases." : "No gateway requests yet."}</p>}
    {data?.rows.filter(row=>!query || query===row.id).map(row => <Case key={row.id} row={row} reviewer={reviewer} selected={query === row.id}
      keyActive={data.keys.some(k => k.id === row.key_id)}
      destination={data.partners.find(p => p.id === row.partner_id)?.name} reload={feed.reload} />)}
    <div className="row-actions">
      {offset > 0 && <button className="data-button secondary" onClick={() => setOffset(offset - 25)}>Previous</button>}
      {data?.more && <button className="data-button secondary" onClick={() => setOffset(offset + 25)}>Next</button>}
    </div>
  </section>;
}
