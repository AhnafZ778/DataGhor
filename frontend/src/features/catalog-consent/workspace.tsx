"use client";
// Owner: Anik Rahman

import Link from "next/link";
import { useState } from "react";

import { request } from "@/components/api";
import { Empty, Feedback, Field, Panel, useAction, useRead } from "@/components/feature";
import { useSession } from "@/components/session";

const catalog = "/catalog-consent";
const partners = "/partner-corrections";
const categories = ["Public", "Internal", "Confidential", "Restricted"];
const labels = {
  en: { identity_check: "Identity check", home_delivery: "Home delivery", promo_sms: "Promotional SMS" },
  bn: { identity_check: "পরিচয় যাচাই", home_delivery: "বাড়িতে পণ্য পৌঁছানো", promo_sms: "প্রচারমূলক এসএমএস" },
};
type Permission = { purpose: keyof typeof labels.en; granted: boolean; notice_version: string; notice?: Record<"en" | "bn", string>; updated_at?: string };
type Finding = { id: string; source: string; column_label: string; column_type: string; indicators: string[]; suggested_category: string; reviewed_category?: string; token_purpose?: string | null };
type Explanation = { category: string; explanation: string; source: string };
type Dispute = { correction_id: string; status: string; reason: string; authority_requested: boolean; authority_reference: string | null };
type Correction = { id: string; status: string; refusal_reason?: string; field: string };

function Scan({ officer }: { officer: boolean }) {
  const [offset, setOffset] = useState(0);
  const result = useRead<Finding[]>(catalog + "/findings?limit=50&offset=" + offset, true);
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
    {(offset > 0 || result.data?.length === 50) && <div className="row-actions">
      <button className="data-button secondary" disabled={!offset || result.loading} onClick={() => setOffset(offset - 50)}>Previous findings</button>
      <button className="data-button secondary" disabled={result.data?.length !== 50 || result.loading} onClick={() => setOffset(offset + 50)}>Next findings</button>
    </div>}
  </Panel>;
}

function FindingRow({ finding, officer, reload }: { finding: Finding; officer: boolean; reload: () => void }) {
  const [category, setCategory] = useState(finding.reviewed_category ?? finding.suggested_category);
  const [tokenPurpose, setTokenPurpose] = useState(finding.token_purpose ?? "");
  const [language, setLanguage] = useState("en");
  const [explanation, setExplanation] = useState<Explanation>();
  const review = useAction(reload);
  const explain = useAction();
  return <article className="feature-row">
    <div className="row-actions"><h3>{finding.column_label}</h3>
      <span className="status-label">{finding.reviewed_category ?? finding.suggested_category}</span>
    </div>
    <p>{finding.source} · {finding.column_type} · {finding.reviewed_category ? "Reviewed" : "Suggested"}</p>
    {officer && <form className="row-actions" onSubmit={(event) => {
      event.preventDefault();
      void review.run(() => request(catalog + "/findings/" + finding.id,
        { method: "PUT", body: JSON.stringify({ category, token_purpose: category === "Restricted" && tokenPurpose ? tokenPurpose : null }) }), "Classification saved.");
    }}>
      <select aria-label={finding.column_label + " classification"} className="feature-select" value={category} onChange={(event) => setCategory(event.target.value)}>
        {categories.map((value) => <option key={value}>{value}</option>)}
      </select>
      {category === "Restricted" && <select aria-label={finding.column_label + " protection"} className="feature-select" value={tokenPurpose} onChange={(event) => setTokenPurpose(event.target.value)}>
        <option value="">Encrypted backup</option>
        <option value="identity_check">Token · Identity check</option>
        <option value="home_delivery">Token · Home delivery</option>
        <option value="promo_sms">Token · Promotional SMS</option>
      </select>}
      <button className="data-button secondary" disabled={review.busy}>Save classification</button>
      <select aria-label="Explanation language" className="feature-select" value={language} onChange={(event) => setLanguage(event.target.value)}>
        <option value="en">English</option><option value="bn">বাংলা</option>
      </select>
      <button type="button" className="data-button secondary" disabled={explain.busy} onClick={() => void explain.run(async () => {
        const response = await request<Explanation>(partners + "/findings/" + finding.id + "/explain",
          { method: "POST", body: JSON.stringify({ language }) });
        setExplanation(response);
      })}>Explain finding</button>
    </form>}
    <Feedback {...review} />
    <Feedback {...explain} />
    {explanation && <p className="alert" lang={language}>{explanation.source} · {explanation.category} · {explanation.explanation}</p>}
    {explanation && <div><button type="button" className="data-button secondary" onClick={() => setCategory(explanation.category)}>Use suggested classification</button></div>}
  </article>;
}

function Permissions() {
  const [language, setLanguage] = useState<"en" | "bn">("en");
  const result = useRead<Permission[]>(catalog + "/permissions", true);
  const change = useAction(result.reload);
  return <Panel title={language === "bn" ? "আপনার অনুমতি" : "Your permissions"}>
    <div><select className="feature-select" aria-label="Permission language" value={language} onChange={(event) => {
      const value = event.currentTarget.value;
      if (value === "en" || value === "bn") setLanguage(value);
    }}>
      <option value="en">English</option><option value="bn">বাংলা</option>
    </select></div>
    <p lang={language}>{language === "bn" ? "প্রতিটি কাজের জন্য আলাদা অনুমতি দিন বা প্রত্যাহার করুন।" : "Give or withdraw permission for each purpose separately."}</p>
    <Feedback error={result.error} loading={result.loading} />
    <Feedback {...change} />
    <div className="feature-list" lang={language}>
      {result.data?.map((item) => <div className="feature-row" key={item.purpose}>
        <h3>{labels[language][item.purpose]}</h3>
        {item.notice?.[language] && <p>{item.notice[language]}</p>}
        <p>{item.granted ? language === "bn" ? "অনুমতি দেওয়া হয়েছে" : "Allowed" : language === "bn" ? "অনুমতি নেই" : "Not allowed"}</p>
        <div><button disabled={change.busy} type="button" className={"data-button" + (item.granted ? " secondary" : "")}
          onClick={() => void change.run(() => request(catalog + "/permissions/" + item.purpose, {
            method: "PUT", body: JSON.stringify({ granted: !item.granted, language, notice_version: item.notice_version }),
          }), language === "bn" ? "অনুমতি সংরক্ষিত হয়েছে।" : "Permission saved.")}>
          {item.granted ? language === "bn" ? "প্রত্যাহার করুন" : "Withdraw permission" : language === "bn" ? "অনুমতি দিন" : "Allow"}
        </button></div>
      </div>)}
    </div>
  </Panel>;
}

function Disputes({ customer }: { customer: boolean }) {
  const disputes = useRead<Dispute[]>(catalog + "/disputes", true);
  const corrections = useRead<Correction[]>(partners + "/corrections", customer);
  const action = useAction(disputes.reload);
  const refused = corrections.data?.filter((row) =>
    (row.status === "refused" || row.status === "appealed") && !disputes.data?.some((item) => item.correction_id === row.id),
  );
  return <Panel title={customer ? "Refused corrections and disputes" : "Disputed records"}>
    <Feedback error={disputes.error || corrections.error} loading={disputes.loading} />
    <Feedback {...action} />
    {disputes.data?.length === 0 && !refused?.length && <Empty>No disputes to review.</Empty>}
    {refused?.map((row) => <article className="feature-row" key={row.id}>
      <h3>Refused {row.field} correction</h3><p>{row.refusal_reason}</p>
      <div><button className="data-button" disabled={action.busy} onClick={() => void action.run(
        () => request(catalog + "/disputes/" + row.id, { method: "PUT", body: JSON.stringify({ notify_authority: true }) }),
        "Record marked disputed. Authority notification requested.",
      )}>Dispute and request Authority notice</button></div>
    </article>)}
    {disputes.data?.map((row) => <article className="feature-row" key={row.correction_id}>
      <h3>{row.status}</h3><p>{row.reason}</p>
      <p>{row.authority_reference ? "Authority reference " + row.authority_reference : row.authority_requested ? "Authority notification requested" : "No Authority notification requested"}</p>
      {!customer && row.authority_requested && <a className="data-link secondary" href={"/api/v1" + catalog + "/disputes/" + row.correction_id + "/authority-packet"}>Download Authority packet</a>}
      {!customer && row.authority_requested && !row.authority_reference && <form className="data-form"
        onSubmit={(event) => {
          event.preventDefault();
          const reference = new FormData(event.currentTarget).get("reference");
          void action.run(() => request(catalog + "/disputes/" + row.correction_id + "/authority",
            { method: "PUT", body: JSON.stringify({ reference }) }), "Authority reference recorded.");
        }}>
        <Field label="Authority report reference"><input name="reference" minLength={4} maxLength={120} required /></Field>
        <div><button className="data-button secondary" disabled={action.busy}>Record notification</button></div>
      </form>}
    </article>)}
  </Panel>;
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
      {customer && <Permissions />}
      {(officer || developer) && <Scan officer={officer} />}
      {(officer || customer) && <Disputes customer={customer} />}
      {actor && !customer && !officer && !developer && <Empty>This workspace serves customers, compliance officers, and company developers.</Empty>}
    </div>
  </>;
}
