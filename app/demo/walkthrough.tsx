"use client";

import { ArrowDownToLine, ArrowUpRight, Database, Fingerprint, ShieldCheck, ShoppingBag, Truck } from "lucide-react";
import Link from "next/link";
import { useEffect, useRef, useState } from "react";

import type { TraceEvent } from "@/lib/dataghor";
import type { Walkthrough } from "@/lib/walkthrough";

import { api } from "../client";
import { StorefrontHeader } from "../storefront-header";
import { Badge, code, humanStatus, initials } from "../ui";
import { DeliveryProof } from "./delivery-proof";
import styles from "./walkthrough.module.css";

const time = new Intl.DateTimeFormat("en-GB", { timeStyle: "medium", timeZone: "Asia/Dhaka" });
const requestNames = { correction: "Correction", export: "Data export", erasure: "Erasure" } as const;

function stateLabel(status: string) {
  const labels: Record<string, string> = {
    denied: "Blocked", pending_review: "Awaiting review", pending: "Queued", awaiting_partners: "Awaiting confirmations",
    verified: "Erasure verified", proceeding_hold: "On proceeding hold", retry_needed: "Retry scheduled",
  };
  return labels[status] ?? (status.includes(" ") ? status : humanStatus(status));
}

function TraceRows({ events }: { events: TraceEvent[] }) {
  return <ol className={styles.trace}>
    {events.map((item) => <li key={item.system + item.action + item.reference + item.at}>
      <div><strong>{item.action}</strong><p>{item.system} · {time.format(new Date(item.at))}</p>
        <code title={item.reference}>{item.reference}</code></div>
      <span>{stateLabel(item.status)}</span>
    </li>)}
  </ol>;
}

type StaffDecision = { request_id: string; allowed: boolean; reason: string; count: number; policy: string };

function StaffExport({ id, dashboard }: { id: number; dashboard: string }) {
  const [attempt, setAttempt] = useState<{ request_id: string; bulk: boolean }>();
  const [decision, setDecision] = useState<StaffDecision>();
  const [error, setError] = useState("");
  const [busy, setBusy] = useState(false);
  async function submit(data: { request_id: string; bulk: boolean }) {
    setBusy(true);
    setError("");
    setDecision(undefined);
    setAttempt(data);
    try {
      setDecision(await api<StaffDecision>("customers/" + id + "/staff-export", { data }));
    } catch (err) {
      setError(err instanceof Error ? err.message : "Export unavailable.");
    } finally { setBusy(false); }
  }
  return <section className={styles.card}>
    <h3>Staff export</h3>
    <p>Send one delivery to the courier inbox or request all active customers’ NIDs and phone numbers for an external destination.</p>
    <div className={styles.controls}>
      <button className="button secondary" disabled={busy} onClick={() => void submit({ request_id: crypto.randomUUID(), bulk: false })}>Send masked delivery</button>
      <button className="button primary" disabled={busy} onClick={() => void submit({ request_id: crypto.randomUUID(), bulk: true })}>Request bulk export</button>
    </div>
    {busy && <p role="status">Checking export policy…</p>}
    {error && <p role="alert">{error}</p>}
    {decision && <div role="status">
      <strong>{decision.allowed ? "Delivered to courier inbox" : "Blocked · " + decision.reason}</strong>
      <p>{decision.count} requested · {decision.allowed ? decision.count : 0} released · {decision.policy}</p>
      <a className="square-link" href={dashboard + "/?case=" + decision.request_id + "#protection"} target="_blank" rel="noreferrer">Review {decision.request_id.slice(0, 8)} in DataGhor <ArrowUpRight size={14} /></a>
    </div>}
    {attempt && <button className="text-button" disabled={busy} onClick={() => void submit(attempt)}>Retry export request</button>}
  </section>;
}

export function WalkthroughPage({ initial }: { initial: number | null }) {
  const [id, setId] = useState(initial);
  const [state, setState] = useState<Walkthrough | null>(null);
  const [failure, setFailure] = useState("");
  const [readError, setReadError] = useState("");
  const [message, setMessage] = useState("");
  const [busy, setBusy] = useState(false);
  const [revision, setRevision] = useState(0);
  const running = useRef(false);
  const current = state?.customer.id === id ? state : null;
  const customer = current?.customer;
  const observation = current?.middleware;
  const lastDelivery = current?.last_delivery;
  const frozen = observation?.account === "frozen";
  const stopped = !customer || !current?.online || !!readError || customer.erased || frozen;
  const granted = observation?.delivery_consent === true;
  const exportRow = observation?.requests.find((row) => row.kind === "export" && ["approved", "ready"].includes(row.status));
  const releaseAvailable = exportRow?.source_collected === true;
  const correction = observation?.requests.find((row) => row.kind === "correction");
  const erasure = observation?.requests.find((row) => row.kind === "erasure");
  const reviewURL = customer?.subject_id && current ? current.dashboard + "/review?subject=" + encodeURIComponent(customer.subject_id) : null;

  function select(id: number) {
    setId(id);
    setReadError("");
    const url = new URL(window.location.href);
    url.searchParams.set("customer", String(id));
    window.history.replaceState(null, "", url);
  }

  useEffect(() => {
    if (initial !== null) return;
    const controller = new AbortController();
    api<{ id: number | null }>("walkthrough/fresh", { signal: controller.signal })
      .then(({ id }) => {
        if (controller.signal.aborted) return;
        if (id) select(id);
        else setReadError("All sample customers have been used. Open the customer directory to revisit one.");
      })
      .catch((error: Error) => { if (!controller.signal.aborted) setReadError(error.message); });
    return () => controller.abort();
  }, [initial]);

  useEffect(() => {
    if (!id) return;
    const controller = new AbortController();
    let timer: ReturnType<typeof setTimeout>;
    async function update() {
      try {
        const next = await api<Walkthrough>("walkthrough/" + id, { signal: controller.signal });
        if (!controller.signal.aborted) { setState(next); setReadError(""); }
      } catch (error) {
        if (!controller.signal.aborted) setReadError(error instanceof Error ? error.message : "Live status could not be loaded.");
      } finally {
        if (!controller.signal.aborted) timer = setTimeout(() => void update(), 2_500);
      }
    }
    void update();
    return () => { controller.abort(); clearTimeout(timer); };
  }, [id, revision]);

  async function run(work: () => Promise<string>) {
    if (running.current) return;
    running.current = true;
    setBusy(true);
    setFailure("");
    setMessage("");
    try { setMessage(await work()); }
    catch (error) { setFailure(error instanceof Error ? error.message : "This action could not be completed."); }
    finally {
      setRevision((value) => value + 1);
      setBusy(false);
      running.current = false;
    }
  }

  function fresh() {
    return run(async () => {
      const { id: freshId } = await api<{ id: number | null }>("walkthrough/fresh" + (id ? "?except=" + id : ""));
      if (!freshId) throw new Error("All sample customers have been used. Choose an existing customer from the directory.");
      select(freshId);
      return "Fresh synthetic customer selected.";
    });
  }

  function customerAction(action: "protect" | "disclosure", requestId?: string) {
    if (!customer) return;
    return run(async () => {
      const path = "customers/" + customer.id + "/" + action;
      if (action === "protect") {
        await api(path, { data: {} });
        return "Protected record submitted. Watch the encrypted backup status.";
      }
      const response = await api<{ state: string; confirmed_at: string | null }>(path, {
        data: { request_id: requestId ?? crypto.randomUUID() },
      });
      if (response.state === "denied") return "DataGhor blocked this courier request.";
      if (response.confirmed_at) return "The demo courier received the authorized fields.";
      return "DataGhor allowed the request. Courier receipt is still unconfirmed.";
    });
  }

  function privacyAction(action: "consent" | "correction" | "export" | "erase") {
    if (!customer) return;
    return run(async () => {
      await api("customers/" + customer.id + "/preview", { data: {} });
      let data: object = {};
      if (action === "consent") {
        if (!current?.notice) throw new Error("The consent notice is temporarily unavailable.");
        data = { purpose: "home_delivery", granted: !granted, language: "en", notice_version: current.notice.version };
      }
      if (action === "correction") {
        const image = await fetch("/demo/address-evidence.png");
        if (!image.ok) throw new Error("The synthetic evidence image could not be loaded.");
        const form = new FormData();
        form.set("field", "address");
        form.set("value", "Demo delivery address, " + customer.city + " · " + code(customer.id));
        form.set("evidence", await image.blob(), "synthetic-evidence.png");
        data = form;
      }
      await api("privacy/" + action, { data, customer: customer.id });
      if (action === "consent") return granted ? "Delivery consent withdrawn. Try another courier request." : "Delivery consent granted.";
      return "Request sent to the DataGhor reviewer.";
    });
  }

  function download(format: "pdf" | "json", requestId: string) {
    if (!customer) return;
    return run(async () => {
      await api("customers/" + customer.id + "/preview", { data: {} });
      const response = await fetch("/api/exports/" + requestId + "/" + format + "?customer=" + customer.id, { cache: "no-store" });
      if (!response.ok) {
        const error = await response.json().catch(() => null);
        throw new Error(error?.error || "DataGhor could not release this export.");
      }
      const url = URL.createObjectURL(await response.blob());
      const link = document.createElement("a");
      link.href = url;
      link.download = "dataghor-data." + format;
      link.click();
      setTimeout(() => URL.revokeObjectURL(url), 1000);
      return format.toUpperCase() + " export downloaded.";
    });
  }

  const events = [...(observation?.events ?? []), ...(current?.courier_events ?? [])]
    .sort((first, second) => Date.parse(second.at) - Date.parse(first.at));

  return <div className={styles.page}>
    <a className="skip" href="#walkthrough">Skip to walkthrough</a>
    <StorefrontHeader dashboard={current?.dashboard} online={readError ? false : current?.online}>
      <Link href="/">Customers</Link>
      <Link href="/demo" aria-current="page">Live walkthrough</Link>
    </StorefrontHeader>
    <main id="walkthrough" tabIndex={-1} className={styles.main}>
      <header className={styles.intro} data-dark-hero>
        <div className={styles.introCopy}>
          <p className={styles.demoLabel}>Storefront demo</p>
          <h1>Live walkthrough</h1><p>Run a synthetic customer action and follow its result across both apps.</p>
          <div className={styles.controls}>
            <button type="button" className="button hero-button" disabled={busy} onClick={() => void fresh()}>Use fresh customer</button>
            {customer && <a className={styles.jump} href="#observed-activity">Jump to trace</a>}
          </div>
        </div>
        {customer && <section className={styles.flow} aria-label="Systems in this walkthrough">
          <div className={styles.person}>
            <span className={styles.nodeIcon}>{customer.erased ? <ShoppingBag size={18} aria-hidden /> : initials(customer.name)}</span>
            <div><strong>{customer.erased ? "Erased customer" : customer.name}</strong><p>{code(customer.id)}{customer.city && " · " + customer.city} · {customer.orders} {customer.orders === 1 ? "order" : "orders"}</p></div>
          </div>
          <div className={styles.flowNode}><span className={styles.nodeIcon}><ShieldCheck size={18} aria-hidden /></span><div><strong>DataGhor API</strong><p>{!current.online ? "Status unavailable" : observation?.account === "erased" ? "Erasure recorded" : customer.subject_id ? "Customer linked" : "Ready to link"}</p></div></div>
          <div className={styles.flowNode}><span className={styles.nodeIcon}><Database size={18} aria-hidden /></span><div><strong>Backup and courier</strong><p>{customer.courier_copies} demo courier {customer.courier_copies === 1 ? "copy" : "copies"}</p></div></div>
        </section>}
      </header>
      {failure && <p className="notice error" role="alert">{failure}</p>}
      {message && <p className="notice success" role="status">{message}</p>}
      {(readError || current?.error) && <p className="notice error" role="alert">{readError || current?.error}</p>}
      {!current && !readError && <p role="status">Loading synthetic customer…</p>}
      <div className={styles.workspace}>
        {customer && <section className={styles.actions} aria-labelledby="storefront-actions">
          <div className={styles.columnHeader}><ShoppingBag size={19} aria-hidden /><h2 id="storefront-actions">Padma Market actions</h2></div>
          {customer.erased || frozen ? <div className={styles.card}>
            <h3>{customer.erased ? "Storefront record erased" : "Account frozen"}</h3>
            <p>{customer.erased ? "The source orders have been removed. Follow final acknowledgments in the trace." : "DataGhor has paused changes while the erasure is processed."}</p>
          </div> : <>
            <section className={styles.card}>
              <h3>Protect the record</h3>
              <p>Apply the approved field rules and queue the encrypted backup.</p>
              <button className="button primary" type="button" disabled={busy || stopped || Boolean(observation?.backup)}
                onClick={() => void customerAction("protect")}><Fingerprint size={17} aria-hidden />{observation?.backup ? "Record protected" : "Protect record"}</button>
            </section>
            <section className={styles.card}>
              <h3>Consent and courier</h3>
              <p>{granted ? "Delivery sharing is permitted by this customer." : "Delivery sharing requires this customer’s consent."}</p>
              {current?.notice && <p>{current.notice.text.en}</p>}
              <div className={styles.controls}>
                <button className="button secondary" type="button" disabled={busy || stopped || !current?.notice} onClick={() => void privacyAction("consent")}>
                  {granted ? "Withdraw delivery consent" : "Grant delivery consent"}</button>
                <button className="button primary" type="button" disabled={busy || stopped} onClick={() => void customerAction("disclosure")}><Truck size={17} aria-hidden />Send to courier</button>
              </div>
              {lastDelivery && <div className={styles.last}>
                <div><strong>{lastDelivery.confirmed_at ? "Courier copy confirmed" : stateLabel(lastDelivery.state)}</strong><code title={lastDelivery.id}>{lastDelivery.id}</code></div>
                <button className="text-button" type="button" disabled={busy || stopped} onClick={() => void customerAction("disclosure", lastDelivery.id)}>Retry same request</button>
              </div>}
            </section>
            <StaffExport key={customer.id} id={customer.id} dashboard={current.dashboard} />
            <section className={styles.card}>
              <h3>Customer requests</h3>
              <p>The reviewer decides in DataGhor. This view updates as each request moves.</p>
              {customer.address && <p>Storefront address <strong>{customer.address}</strong></p>}
              <div className={styles.controls}>
                <button className="button secondary" type="button" disabled={busy || stopped || ["pending", "appealed"].includes(correction?.status ?? "")}
                  onClick={() => void privacyAction("correction")}>Request address correction</button>
                <button className="button secondary" type="button" disabled={busy || stopped || observation?.requests.some((row) => row.kind === "export" && row.status === "pending_review")}
                  onClick={() => void privacyAction("export")}>Request export</button>
                <button className="button secondary" type="button" disabled={busy || stopped || !!(erasure && erasure.status !== "refused")}
                  onClick={() => void privacyAction("erase")}>Request erasure</button>
              </div>
              {exportRow && !releaseAvailable && <p>Request a fresh export with the storefront snapshot.</p>}
              {exportRow && releaseAvailable && <div className={styles.controls}>
                <ArrowDownToLine size={16} aria-hidden />
                {(["pdf", "json"] as const).map((format) => <button key={format} type="button" className="text-button"
                  disabled={busy || stopped} onClick={() => void download(format, exportRow.id)}>Download {format.toUpperCase()}</button>)}
              </div>}
            </section>
          </>}
        </section>}
        <section className={styles.evidence} aria-labelledby="observed-activity">
          <div className={styles.columnHeader}><ShieldCheck size={20} aria-hidden /><h2 id="observed-activity" tabIndex={-1}>DataGhor trace</h2></div>
          <div className={styles.card}>
            <div className={styles.statusHead}>
              <Badge tone={current?.online && !readError ? "good" : "neutral"}>{current?.online && !readError ? "Live" : "Waiting for connection"}</Badge>
              {observation && <span>Checked {time.format(new Date(observation.observed_at))} Dhaka time</span>}
              {reviewURL && <a className="square-link" href={reviewURL} target="_blank" rel="noreferrer">Review this customer <ArrowUpRight size={14} aria-hidden /></a>}
            </div>
            <dl className={styles.facts}>
              <div><dt>Identity field</dt><dd>{observation?.backup?.tokenized ? "Tokenized" : "No token observed"}</dd></div>
              <div><dt>Encrypted backup</dt><dd>{observation?.backup ? "v" + observation.backup.version + " · " + stateLabel(observation.backup.status) : "No record observed"}</dd></div>
              <div><dt>Delivery consent</dt><dd>{granted ? "Granted" : observation?.delivery_consent === false ? "Withdrawn" : "No grant observed"}</dd></div>
              <div><dt>Storefront scan</dt><dd>{observation?.scan ? stateLabel(observation.scan) : "No scan observed"}</dd></div>
            </dl>
            {!!observation?.requests.length && <ul className={styles.requests} aria-label="Current requests">
              {(["correction", "export", "erasure"] as const).map((kind) => {
                const row = observation.requests.find((item) => item.kind === kind);
                return row && <li key={kind}><strong>{requestNames[kind]}</strong><span>{stateLabel(row.status)}{row.status === "pending_review" && row.source_collected && " · source collected"}</span></li>;
              })}
            </ul>}
          </div>
          {customer && !customer.erased && !current?.error && <DeliveryProof dashboard={current.dashboard} decisions={observation?.delivery_decisions ?? []} receipts={current?.courier_events ?? []} />}
          <div className={styles.card}>
            <h3>Recent activity</h3>
            {events.length ? <TraceRows events={events.slice(0, 6)} /> : <p>Activity appears when this customer is linked to DataGhor.</p>}
            {events.length > 6 && <details className={styles.more}><summary>Earlier activity</summary><TraceRows events={events.slice(6)} /></details>}
          </div>
        </section>
      </div>
    </main>
  </div>;
}
