"use client";

import {
  Activity, ArrowDownToLine, ArrowUpRight, BadgeCheck, Box, CircleAlert, Fingerprint,
  LoaderCircle, RefreshCw, ShieldCheck, Truck, X,
} from "lucide-react";
import { useRef, useState, type FormEvent, type ReactNode, type Ref } from "react";
import { api } from "./client";

import type { Customer, Delivery } from "@/lib/db";
import type { CustomerNotice, Correction, Dispute, Erasure, ExportRequest, Permission } from "@/lib/dataghor";

export type Profile = {
  customer: Customer;
  orders: { id: number; amount: number; ordered_on: string }[];
  deliveries: Delivery[];
};
export type Privacy = {
  customer: Pick<Customer, "id" | "name" | "city" | "email">;
  settings: Permission[]; permissionsPaused: boolean;
  inbox: { disclosure_id: string; received_at: string; message: string }[];
  requests: { corrections: Correction[]; exports: ExportRequest[]; erasures: Erasure[]; disputes: Dispute[]; notices: CustomerNotice[] };
};

const amount = new Intl.NumberFormat("en-BD");
const datetime = new Intl.DateTimeFormat("en-GB", {
  timeZone: "Asia/Dhaka", day: "numeric", month: "short", hour: "2-digit", minute: "2-digit",
});
export const humanStatus = (state: string) => state.replaceAll("_", " ");
export const code = (id: number) => "PM-" + String(id).padStart(4, "0");
export const initials = (name: string) => name.split(" ").slice(0, 2).map((v) => v[0]).join("");
export const money = (value: number) => "৳" + amount.format(value);
export const when = (date: string) => datetime.format(Date.parse(date));

export function Badge({ tone = "neutral", children }: { tone?: "neutral" | "good" | "attention"; children: ReactNode }) {
  return <span className={"status status-" + tone}><i aria-hidden />{children}</span>;
}

const deliveryReasons: Record<string, string> = {
  destination_not_approved: "The destination is missing from the approved list.",
  destination_check_unavailable: "The destination list could not be checked.",
  consent_missing: "Home delivery consent is off.",
  partner_paused: "The courier is paused.",
  partner_blocked: "The courier is blocked.",
  upstream_unconfirmed: "DataGhor did not confirm the result. Retry with the same request ID.",
};

export function DeliveryLog({ data, compact, retry, busy }: {
  data: Delivery[]; compact?: boolean; retry?: (row: Delivery) => void; busy?: boolean;
}) {
  if (!data.length) return <div className="empty"><Activity size={21} aria-hidden /><p>No courier attempts yet.</p></div>;
  return <ul className="delivery-list">
    {data.map((row) => <li key={row.id} className="event-row">
      <div className={"event-icon " + (row.state === "allowed" ? "positive" : row.state === "denied" ? "negative" : "")}>
        {row.state === "denied" ? <CircleAlert size={17} /> : <Truck size={17} />}
      </div>
      <div className="event-detail">
        <strong>{compact ? "Courier disclosure" : (row.name || code(row.customer_id))}</strong>
        <span>{when(row.created_at)} · {row.id.slice(0, 8)}{row.retries ? " · " + row.retries + " retried" : ""}</span>
        {row.reason && <small>{deliveryReasons[row.reason] || humanStatus(row.reason)}</small>}
        {row.confirmed_at && <small>Received by demo courier</small>}
      </div>
      <div className="event-actions">
        <Badge tone={row.state === "allowed" ? "good" : row.state === "denied" ? "attention" : "neutral"}>
          {row.state === "allowed" ? row.confirmed_at ? "Delivered" : "Accepted" : row.state === "denied" ? "Blocked" : "Pending"}
        </Badge>
        {retry && <button className="text-button" type="button" disabled={busy} onClick={() => retry(row)}>Retry same request</button>}
      </div>
    </li>)}
  </ul>;
}

export function CustomerPanel({ profile, loading, busy, headingRef, action, onClose, retry }: {
  profile: Profile | null; loading: boolean; busy: string | null; headingRef: Ref<HTMLHeadingElement>;
  action: (name: string) => void; onClose: () => void; retry: (row: Delivery) => void;
}) {
  if (!profile) return <div className="panel placeholder" aria-live="polite">{loading ? "Loading customer…" : "Select a customer to see their DataGhor activity."}</div>;
  const { customer, orders, deliveries } = profile;
  const linked = !!customer.subject_id;
  const protectedByPolicy = customer.sync_stage === "policy_protected";
  const synced = customer.sync_status === "synced" && (customer.sync_stage === "protected" || protectedByPolicy);
  return <section className="panel customer-detail" aria-label="Selected customer" aria-busy={loading || !!busy}>
    <header className="customer-header">
      <span className="avatar avatar-large">{initials(customer.name)}</span>
      <div><h2 ref={headingRef} tabIndex={-1}>{customer.name}</h2><p>{code(customer.id)} · {customer.city}</p></div>
      <button className="icon-button close-detail" onClick={onClose} type="button" aria-label="Close customer details"><X size={17} /></button>
    </header>
    <div className="detail-body">
      {customer.disputed && <Badge tone="attention">Disputed</Badge>}
      {customer.address && <div className="detail-line"><span>Delivery address</span><strong>{customer.address}</strong></div>}
      <div className="detail-line"><span>Storefront orders</span><strong>{orders.length}</strong></div>
      {orders[0] && <div className="detail-line"><span>Latest order</span><strong>{money(orders[0].amount)}</strong></div>}
      <div className="detail-divider" />
      <div className="detail-heading"><h3>DataGhor link</h3><Badge tone={linked ? "good" : "neutral"}>{linked ? "Linked" : "Unlinked"}</Badge></div>
      {linked && <code className="subject-id" title={customer.subject_id ?? undefined}>Subject {customer.subject_id}</code>}
      <div className="detail-heading"><h3>Dhaka backup</h3><Badge tone={synced ? "good" : customer.sync_status === "failed" ? "attention" : "neutral"}>
        {synced ? "Synced" : customer.record_id ? (customer.sync_stage === "protected" || protectedByPolicy) ? humanStatus(customer.sync_status || "pending") : "Protection pending" : "Awaiting record"}
      </Badge></div>
      {customer.record_version && <div className="detail-line"><span>Protected record</span><strong>Version {customer.record_version}</strong></div>}
      {customer.token_hint && <div className="detail-line"><span>Identity token</span><code>{customer.token_hint}</code></div>}
      <div className="customer-actions">
        {customer.sync_stage !== "protected" && !protectedByPolicy && <button className="button secondary" type="button" disabled={!!busy || loading} onClick={() => action("protect")}><Fingerprint size={16} /> Protect record</button>}
        <button className="button secondary" type="button" disabled={!!busy || loading} onClick={() => action("walkthrough")}>Live walkthrough</button>
        <button className="button secondary" type="button" disabled={!!busy || loading} onClick={() => action("preview")}><ShieldCheck size={16} /> Open privacy</button>
        <button className="button primary" type="button" disabled={!!busy || loading} onClick={() => action("disclosure")}><Truck size={16} /> Send to courier</button>
      </div>
      {busy && <div className="inline-wait" role="status"><LoaderCircle className="spin" size={15} /> Contacting DataGhor…</div>}
    </div>
    <section className="detail-log"><h3>Recent attempts</h3><DeliveryLog data={deliveries.slice(0, 3)} compact retry={retry} busy={!!busy || loading} /></section>
  </section>;
}

const purposes: Record<string, { en: string; bn: string; caption: string; bangla: string }> = {
  identity_check: { en: "Identity check", bn: "পরিচয় যাচাই", caption: "Allow the store to verify your identity.", bangla: "দোকানকে আপনার পরিচয় যাচাই করার অনুমতি দিন।" },
  home_delivery: { en: "Home delivery", bn: "হোম ডেলিভারি", caption: "Share delivery details with the assigned courier.", bangla: "নির্ধারিত কুরিয়ারের সঙ্গে ডেলিভারির তথ্য শেয়ার করুন।" },
  promo_sms: { en: "Promotional SMS", bn: "প্রচারমূলক এসএমএস", caption: "Allow SMS updates about promotions.", bangla: "অফার সংক্রান্ত এসএমএস পাওয়ার অনুমতি দিন।" },
};

export function ConsentSettings({ settings, lang, setLang, change, busy, paused }: {
  settings: Permission[]; lang: "en" | "bn"; setLang: (lang: "en" | "bn") => void;
  change: (purpose: string, granted: boolean, version: string) => void; busy: string | null; paused: boolean;
}) {
  const bn = lang === "bn";
  return <>
      <div className="section-heading permission-heading">
        <h2 lang={lang}>{bn ? "সম্মতি ও অনুমতি" : "Consent and permissions"}</h2>
        <div className="segmented" aria-label="Consent display language">
          <button type="button" aria-pressed={!bn} onClick={() => setLang("en")}>English</button>
          <button type="button" lang="bn" aria-pressed={bn} onClick={() => setLang("bn")}>বাংলা</button>
        </div>
      </div>
      {paused && <p className="empty">Permissions are paused while DataGhor processes this account.</p>}
      {settings.map((setting) => {
        const copy = purposes[setting.purpose];
        if (!copy) return null;
        return <div key={setting.purpose} className="permission-row">
          <div lang={lang}><strong>{copy[lang]}</strong><p>{setting.notice?.[lang] ?? (bn ? copy.bangla : copy.caption)}</p>
            <small>{setting.notice_version}{setting.updated_at ? " · " + when(setting.updated_at) : ""}</small></div>
          <button type="button" className={"button " + (setting.granted ? "secondary" : "primary")} disabled={!!busy}
            aria-label={(setting.granted ? (bn ? "প্রত্যাহার " : "Withdraw ") : (bn ? "অনুমতি দিন " : "Grant ")) + copy[lang]}
            onClick={() => change(setting.purpose, !setting.granted, setting.notice_version)}>
            {setting.granted ? (bn ? "প্রত্যাহার" : "Withdraw") : (bn ? "অনুমতি দিন" : "Grant")}
          </button>
        </div>;
      })}
  </>;
}

export function PrivacyPanel({ privacy, busy, lang, setLang, change, submitRight, refresh, close, dashboard }: {
  privacy: Privacy; busy: string | null; lang: "en" | "bn"; setLang: (lang: "en" | "bn") => void;
  change: (purpose: string, granted: boolean, version: string) => void; submitRight: (action: string, form?: object | FormData) => void;
  refresh: () => void; close: () => void; dashboard?: string;
}) {
  const consentDialog = useRef<HTMLDialogElement>(null);
  const { customer, settings, requests } = privacy;
  function correction(event: FormEvent<HTMLFormElement>) {
    event.preventDefault();
    submitRight("correction", new FormData(event.currentTarget));
  }
  return <div className="privacy-grid">
    <section className="panel permissions">
      <header className="section-heading">
        <div><div className="preview-person"><span className="avatar">{initials(customer.name)}</span><div><strong>{customer.name}</strong><p>{code(customer.id)} · Customer preview</p></div></div></div>
        <button className="button secondary" onClick={close} disabled={!!busy}>Exit preview</button>
      </header>
      <ConsentSettings settings={settings} lang={lang} setLang={setLang} change={change} busy={busy} paused={privacy.permissionsPaused} />
      <button type="button" className="button secondary" onClick={() => consentDialog.current?.showModal()}>Open consent pop-up</button>
      <dialog ref={consentDialog} className="panel permissions" aria-label="Consent preferences">
        <ConsentSettings settings={settings} lang={lang} setLang={setLang} change={change} busy={busy} paused={privacy.permissionsPaused} />
        <form method="dialog"><button className="button secondary">{lang === "bn" ? "বন্ধ করুন" : "Close preferences"}</button></form>
      </dialog>
      <PromotionalInbox key={customer.id} customer={customer.id} paused={privacy.permissionsPaused} initial={privacy.inbox} />
    </section>
    <section className="panel rights">
      <header className="section-heading">
        <div><h2>Data requests</h2><p>Reviewed by DataGhor staff.</p></div>
        <button className="icon-button" type="button" disabled={!!busy} onClick={refresh} aria-label="Refresh data requests"><RefreshCw size={16} /></button>
        {dashboard && <a className="square-link" href={dashboard} target="_blank" rel="noreferrer" aria-label="Open the DataGhor dashboard"><ArrowUpRight size={17} /></a>}
      </header>
      {!!requests.notices?.length && <details className="correction">
        <summary>Correction notices ({requests.notices.filter(item => !item.read_at).length} unread)</summary>
        <ul className="request-list">{requests.notices.map(item => <li key={item.id}>
          <div><strong>Correction {item.status}</strong><p>{item.reason}</p><small>{when(item.created_at)}</small></div>
          {!item.read_at && <button className="text-button" disabled={!!busy}
            onClick={() => submitRight("notice", {id: item.id})}>Mark as read</button>}
        </li>)}</ul>
      </details>}
      <div className="right-buttons">
        <button className="button secondary" disabled={!!busy} onClick={() => submitRight("export")}><ArrowDownToLine size={16} /> Request export</button>
        <button className="button secondary" disabled={!!busy} onClick={() => submitRight("erase")}><Box size={16} /> Request erasure</button>
      </div>
      <details className="correction">
        <summary>Request a correction</summary>
        <form className="correction-form" onSubmit={correction}>
          <label>Field<select name="field"><option value="name">Name</option><option value="address">Address</option></select></label>
          <label>Corrected value<input name="value" required minLength={2} maxLength={240} /></label>
          <label>Evidence type<select name="document_kind"><option value="nid">National ID</option><option value="passport">Passport</option></select></label>
          <label>Synthetic PNG or JPEG evidence<input required type="file" name="evidence" accept="image/png,image/jpeg" /></label>
          <button className="button primary" disabled={!!busy}>Submit correction</button>
        </form>
      </details>
      {!requests.erasures.length && !requests.exports.length && !requests.corrections.length ? <div className="empty">
        <BadgeCheck size={20} aria-hidden /><p>No data requests yet.</p>
      </div> : <ul className="request-list">
        {requests.corrections.map((item) => <li key={item.id}>
          <div><strong>{humanStatus(item.field)} correction</strong><p>{item.proposed_value}</p>{item.refusal_reason && <p>{item.refusal_reason}</p>}</div>
          <div><Badge tone={item.status === "approved" ? "good" : item.status === "refused" ? "attention" : "neutral"}>{humanStatus(item.status)}</Badge>
            {item.status === "refused" && (requests.disputes.some((row) => row.correction_id === item.id) ? <small>Disputed</small> :
              <button className="text-button" disabled={!!busy} onClick={() => submitRight("dispute", { correction_id: item.id })}>Dispute</button>)}</div>
        </li>)}
        {requests.exports.map((item) => <li key={item.id}>
          <div><strong>Data export</strong>{["approved", "ready"].includes(item.state) && <div className="export-links">
            <a href={"/api/exports/" + item.id + "/pdf?customer=" + customer.id}>PDF</a><a href={"/api/exports/" + item.id + "/json?customer=" + customer.id}>JSON</a>
          </div>}</div><Badge>{humanStatus(item.state)}</Badge>
        </li>)}
        {requests.erasures.map((item) => <li key={item.id}>
          <strong>DataGhor erasure</strong><Badge>{humanStatus(item.status)}</Badge>
        </li>)}
      </ul>}
    </section>
  </div>;
}


function PromotionalInbox({ customer, paused, initial }: { customer: number; paused: boolean; initial: Privacy["inbox"] }) {
  const [result, setResult] = useState("");
  const [messages, setMessages] = useState<Privacy["inbox"]>(initial ?? []);
  const [busy, setBusy] = useState(false);
  const pending = useRef<string | null>(null);
  async function send() {
    setBusy(true);
    pending.current ??= crypto.randomUUID();
    try {
      const response = await api<{ allowed: boolean; confirmed: boolean; inbox: typeof messages }>("privacy/promotional-sms",
        { customer, data: { id: pending.current } });
      pending.current = null;
      setMessages(response.inbox);
      setResult(response.confirmed ? "The demo inbox received the promotion." : response.allowed ? "Allowed. The demo inbox has yet to confirm receipt." : "Blocked. No new text reached the demo inbox.");
    } catch (error) {
      setResult(error instanceof Error ? error.message : "The request could not be verified.");
    } finally { setBusy(false); }
  }
  return <details className="correction">
    <summary>Demo promotional SMS</summary>
    <button className="button secondary" type="button" disabled={busy || paused} onClick={() => void send()}>Send demo promotion</button>
    {result && <p role="status">{result}</p>}
    <ul className="request-list">{messages.map((message) =>
      <li key={message.disclosure_id}><strong>{message.message}</strong><small>{when(message.received_at)}</small></li>)}</ul>
  </details>;
}
