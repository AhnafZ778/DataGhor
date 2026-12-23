"use client";

import {
  ArrowRight, Presentation, ChevronLeft, ChevronRight, CircleAlert, Link2, Search,
  ShieldCheck, Truck, UsersRound, X,
} from "lucide-react";
import { useEffect, useRef, useState } from "react";

import Image from "next/image";
import Link from "next/link";
import { useRouter } from "next/navigation";

import parcelHandoff from "./art/parcel-handoff.webp";
import { PairPanel, type Pairing } from "./pairing";
import { api, ApiError } from "./client";
import { StorefrontHeader } from "./storefront-header";
import type { Customer, Delivery } from "@/lib/db";
import type { Permission } from "@/lib/dataghor";
import { Badge, code, CustomerPanel, DeliveryLog, initials, PrivacyPanel, type Privacy, type Profile } from "./ui";

type View = "customers" | "privacy" | "deliveries";
type Directory = {
  customers: (Customer & { orders: number })[];
  stats: { customers: number; linked: number; deliveries: number };
  page: number; pages: number; total: number; pageSize: number;
};
type Connection = { pairing?:Pairing|null; online: boolean; dashboard: string; entitlement: string };


const tabs = [
  { value: "customers", label: "Customers", icon: UsersRound },
  { value: "privacy", label: "Privacy", icon: ShieldCheck },
  { value: "deliveries", label: "Delivery activity", icon: Truck },
] as const;
const number = new Intl.NumberFormat("en-BD");

export default function Storefront() {
  const router = useRouter();
  const [view, setView] = useState<View>("customers");
  const [query, setQuery] = useState("");
  const [page, setPage] = useState(1);
  const [selected, setSelected] = useState<number | null>(null);
  const [detailOpen, setDetailOpen] = useState(true);
  const [directory, setDirectory] = useState<Directory>();
  const [profile, setProfile] = useState<Profile | null>(null);
  const [privacy, setPrivacy] = useState<Privacy | null>(null);
  const [deliveries, setDeliveries] = useState<Delivery[]>();
  const [connection, setConnection] = useState<Connection>();
  const [revision, setRevision] = useState(0);
  const [busy, setBusy] = useState<string | null>(null);
  const [message, setMessage] = useState("");
  const [error, setError] = useState("");
  const [lang, setLang] = useState<"en" | "bn">("en");
  const presentation = !!connection?.pairing;
  const locked = !connection || (presentation && !connection.online);
  const activeId = selected ?? directory?.customers[0]?.id;
  const selectedProfile = profile?.customer.id === activeId ? profile : null;
  const live = connection?.pairing?.id === activeId ? connection?.pairing?.record : null;
  // The backup worker can finish before the customer detail poll.
  const activeProfile = selectedProfile && live &&
    (selectedProfile.customer.record_version ?? 0) <= live.version ? {
      ...selectedProfile,
      customer: { ...selectedProfile.customer, subject_id:live.subject_id, record_id:live.id,
        sync_stage:"policy_protected", sync_status:live.status, record_version:live.version },
    } : selectedProfile;
  const pendingFocus = useRef<number | null>(null);
  const lastCustomerButton = useRef<HTMLButtonElement | null>(null);
  const detailHeading = useRef<HTMLHeadingElement | null>(null);
  const searchField = useRef<HTMLInputElement | null>(null);
  const shownCustomer = activeProfile?.customer.id;

  useEffect(() => {
    if (detailOpen && shownCustomer === pendingFocus.current) {
      pendingFocus.current = null;
      detailHeading.current?.focus();
    }
  }, [detailOpen, shownCustomer]);

  function chooseCustomer(id: number, button: HTMLButtonElement) {
    lastCustomerButton.current = button;
    if (detailOpen && shownCustomer === id && detailHeading.current) detailHeading.current.focus();
    else pendingFocus.current = id;
    setSelected(id);
    setDetailOpen(true);
    setError("");
    setMessage("");
  }

  function closeDetails() {
    pendingFocus.current = null;
    setDetailOpen(false);
    const origin = lastCustomerButton.current;
    if (origin?.isConnected) origin.focus();
    else searchField.current?.focus();
  }


  useEffect(() => {
    const controller = new AbortController();
    const load = () => {
      api<Directory>("customers?q=" + encodeURIComponent(query) + "&page=" + page, { signal: controller.signal })
        .then(next => {
          if (controller.signal.aborted) return;
          if (!Array.isArray(next?.customers) || !next.stats) throw new Error("Customer list unavailable. Try again.");
          setDirectory(next);
        }).catch((error: Error) => { if (!controller.signal.aborted) setError(error.message); });
    };
    const delay = setTimeout(load, 140);
    const poll = presentation ? setInterval(load, 3000) : undefined;
    return () => { clearTimeout(delay); clearInterval(poll); controller.abort(); };
  }, [query, page, revision, presentation]);

  useEffect(() => {
    if (locked || view !== "customers" || !detailOpen || !activeId) return;
    const controller = new AbortController();
    const refresh = () => api<Profile>("customers/" + activeId, { signal: controller.signal })
      .then(setProfile).catch((error: Error) => {
        if (!controller.signal.aborted) {
          setProfile(null);
          if (!(error instanceof ApiError && error.status === 403)) setError(error.message);
        }
      });
    void refresh();
    const timer = setInterval(refresh, 5_000);
    return () => { controller.abort(); clearInterval(timer); };
  }, [view, detailOpen, activeId, revision, locked]);

  useEffect(() => {
    const controller = new AbortController();
    let timer:ReturnType<typeof setTimeout>;
    async function check() {
      let interval=2500;
      try {
        const status=await api<Connection>("connection", {signal:controller.signal});
        if (controller.signal.aborted) return;
        setConnection(status);
        if (status.pairing && !status.online) {
          setView("customers");
          setProfile(null);
          setPrivacy(null);
          setDeliveries(undefined);
          setMessage("");
        }
        interval=status.pairing ? 1750 : 30000;
      } catch {
        if (controller.signal.aborted) return;
        setConnection(previous=>previous && {...previous, online:false,
          pairing:previous.pairing ? {state:"unavailable"} : null});
      }
      timer=setTimeout(check,interval);
    }
    void check();
    return () => { controller.abort(); clearTimeout(timer); };
  }, [revision]);

  useEffect(() => {
    if (view !== "deliveries") return;
    const controller = new AbortController();
    api<Delivery[]>("deliveries", { signal: controller.signal }).then(setDeliveries)
      .catch((error: Error) => { if (!controller.signal.aborted && !(error instanceof ApiError && error.status === 403)) setError(error.message); });
    return () => controller.abort();
  }, [view, revision]);

  async function act(label: string, work: () => Promise<void>) {
    if (busy || locked) return;
    setBusy(label);
    setError("");
    setMessage("");
    try {
      await work();
      setRevision((value) => value + 1);
    } catch (error) {
      setError(error instanceof Error ? error.message : "The request could not be completed.");
      setRevision((value) => value + 1);
    } finally { setBusy(null); }
  }

  function show(next: View) {
    pendingFocus.current = null;
    setMessage("");
    setError("");
    setView(next);
    if (next === "privacy" && !privacy) void api<Privacy>("privacy").then(setPrivacy).catch(() => {});
  }

  function openPrivacy(id: number) {
    return act("privacy", async () => {
      setPrivacy(null);
      await api("customers/" + id + "/preview", { data: {} });
      setPrivacy(await api<Privacy>("privacy?customer=" + id));
      setView("privacy");
    });
  }

  function submitDisclosures(id: number, requestId = crypto.randomUUID()) {
    return act("disclosure", async () => {
      const result = await api<Delivery>("customers/" + id + "/disclosure", { data: { request_id: requestId } });
      setMessage(result.state === "denied" ? "DataGhor blocked the courier disclosure."
        : result.confirmed_at ? "Demo courier confirmed receipt." : "DataGhor accepted the disclosure.");
    });
  }

  function customerAction(action: string) {
    if (!activeId) return;
    if (action === "walkthrough") { router.push("/demo?customer=" + activeId); return; }
    if (action === "preview") { void openPrivacy(activeId); return; }
    if (action === "disclosure") { void submitDisclosures(activeId); return; }
    void act(action, async () => {
      const record = await api<Profile>("customers/" + activeId + "/" + action, { data: {} });
      setProfile(record);
      setMessage(action === "link" ? "Customer linked to DataGhor." : action === "protect"
        ? "Protection applied. Backup status updates automatically." : "Backup status refreshed.");
    });
  }

  function movePage(next: number) {
    pendingFocus.current = null;
    setSelected(null);
    setPage(next);
  }

  const title = tabs.find((tab) => tab.value === view)?.label;
  return <div className="shell">
    <a className="skip" href="#main">Skip to content</a>
    <StorefrontHeader frozen={connection?.pairing?.state==="frozen"} dashboard={connection?.dashboard} online={connection?.online}>
      {tabs.map(({ value, label, icon: Icon }) => <button type="button" key={value}
        aria-current={value === view ? "page" : undefined} disabled={!!busy || (locked && value!=="customers")} onClick={() => show(value)}>
        <Icon size={17} aria-hidden /><span>{label}</span>
      </button>)}
      {locked ? <button type="button" disabled><Presentation size={17} aria-hidden />Live walkthrough</button> :
        <Link href="/demo"><Presentation size={17} aria-hidden />Live walkthrough</Link>}
    </StorefrontHeader>
    <div className="work">
      <main id="main" tabIndex={-1}>
        {connection?.pairing && view==="customers" ? <PairPanel pairing={connection.pairing}
          dashboard={connection.dashboard} id={activeId} name={directory?.customers.find(c=>c.id===activeId)?.name}
          refresh={()=>setRevision(v=>v+1)}/> : <header className={"page-head" + (view === "customers" ? " merchant-hero" : "")}>
          <div>
            {view === "customers" && <p className="merchant-context">Storefront demo</p>}
            <h1>{title}</h1>
            <p>{
              view === "customers" ? "Find a sample customer and follow their data from the storefront to DataGhor."
                : view === "privacy" ? "Preview consent and data rights for a linked customer."
                  : "Follow courier requests from policy decision to inbox."
            }</p>
            {!locked && view === "customers" && <Link className="button hero-button" href="/demo">Open walkthrough <ArrowRight size={17} aria-hidden /></Link>}
          </div>
          {view === "customers" && <div className="merchant-photo">
            <Image src={parcelHandoff} alt="" fill unoptimized loading="eager" sizes="(max-width: 560px) 100vw, 40vw" />
          </div>}
        </header>}
        {presentation && locked && connection?.pairing?.state!=="frozen" && <p className="notice" role="status"><ShieldCheck size={16} />Read-only access. Connect DataGhor to add customers, protect records or send deliveries.</p>}
        {error && <p className="notice error" role="alert"><CircleAlert size={16} />{error}<button type="button" aria-label="Dismiss error" onClick={() => setError("")}><X size={17} /></button></p>}
        {message && <p className="notice success" role="status"><ShieldCheck size={16} />{message}</p>}
        {view === "customers" && <>
          <section className="metrics" aria-label="Storefront totals">
            {([
              ["Synthetic customers", directory?.stats.customers, UsersRound],
              ["Linked to DataGhor", directory?.stats.linked, Link2],
              ["Confirmed courier deliveries", directory?.stats.deliveries, Truck],
            ] as const).map(([label, value, Icon]) => <div className="metric" key={label}>
              <div><p>{label}</p><strong>{value === undefined ? "…" : number.format(value)}</strong></div>
              <span className="metric-icon"><Icon size={19} aria-hidden /></span>
            </div>)}
          </section>
          <div className={"customer-grid" + (detailOpen && !locked ? "" : " customer-grid-wide")}>
            <section className="panel directory" aria-label="Customer directory">
              <div className="section-heading directory-head"><h2>Customer directory</h2>{presentation &&
                <button className="button secondary" disabled={locked || !!busy} onClick={async()=>{
                  setBusy("adding");setError("");
                  try {
                    const added=await api<{id:number}>("demo-customer",{data:{}});
                    setQuery(code(added.id));setPage(1);setSelected(added.id);setDetailOpen(true);
                    setMessage(code(added.id)+" added. Refresh the count in DataGhor.");
                  } catch(e){setError(e instanceof Error ? e.message : "Could not add a customer.");}
                  finally{setBusy(null);}
                }}>Add demo customer</button>}<span>{directory ? number.format(directory.total) + (directory.total === 1 ? " result" : " results") : ""}</span></div>
              <div className="search-box"><Search size={18} aria-hidden /><input ref={searchField} aria-label="Search customers" value={query} placeholder="Search name, city, or customer ID" onChange={(event) => {
                pendingFocus.current = null;
                setQuery(event.currentTarget.value); setSelected(null); setPage(1);
              }} />
                {query && <button type="button" aria-label="Clear search" onClick={() => { setQuery(""); movePage(1); }}><X size={17} /></button>}
              </div>
              {!directory ? <div className="empty"><p>Loading customers…</p></div> : !directory.customers.length ? <div className="empty"><Search size={20} /><p>No customers match this search.</p></div> :
                <div className="table-scroller"><table><thead><tr><th>Customer</th><th className="city-column">City</th><th className="order-column">Orders</th><th>DataGhor</th></tr></thead>
                  <tbody>{directory.customers.map((customer) => <tr key={customer.id} data-selected={!locked && detailOpen && customer.id === activeId}>
                    <td><button className="customer-link" type="button" disabled={locked || !!busy} onClick={(event) => chooseCustomer(customer.id, event.currentTarget)}>
                      <span className={"avatar avatar-" + customer.id % 4}>{initials(customer.name)}</span>
                      <span><strong>{customer.name}</strong><small>{code(customer.id)}</small></span>
                    </button></td>
                    <td className="city-column">{customer.city}</td><td className="order-column">{customer.orders}</td>
                    <td><Badge tone={customer.subject_id ? "good" : "neutral"}>{customer.subject_id ? "Linked" : "Unlinked"}</Badge></td>
                  </tr>)}</tbody>
                </table></div>}
              {directory && directory.total > 0 && <footer className="pagination">
                <span>{(directory.page - 1) * directory.pageSize + 1}–{Math.min(directory.page * directory.pageSize, directory.total)} of {number.format(directory.total)}</span>
                <div><button className="icon-button" type="button" aria-label="Previous page" disabled={directory.page <= 1 || !!busy}
                  onClick={() => movePage(directory.page - 1)}><ChevronLeft size={18} /></button>
                  <span>Page {directory.page} of {directory.pages}</span>
                  <button className="icon-button" type="button" aria-label="Next page" disabled={directory.page >= directory.pages || !!busy}
                    onClick={() => movePage(directory.page + 1)}><ChevronRight size={18} /></button></div>
              </footer>}
            </section>
            {!locked && detailOpen && <CustomerPanel profile={activeProfile} loading={!!activeId && !activeProfile} busy={busy}
              headingRef={detailHeading} action={customerAction} onClose={closeDetails} retry={(row) => void submitDisclosures(row.customer_id, row.id)} />}
          </div>
        </>}
        {!locked && view === "privacy" && (privacy ? <PrivacyPanel privacy={privacy} busy={busy} lang={lang} setLang={setLang}
          dashboard={connection?.dashboard}
          refresh={() => void act("refresh privacy", async () => {
            setPrivacy(await api<Privacy>("privacy?customer=" + privacy.customer.id));
          })}
          change={(purpose, granted, notice_version) => void act("consent", async () => {
            const settings = await api<Permission[]>("privacy/consent", { data: { purpose, granted, language: lang, notice_version }, customer: privacy.customer.id });
            setPrivacy({ ...privacy, settings }); setMessage("Consent saved in DataGhor.");
          })}
          submitRight={(action, data) => void act(action, async () => {
            const requests = await api<Privacy["requests"]>("privacy/" + action, { data: data ?? {}, customer: privacy.customer.id });
            setPrivacy({ ...privacy, requests }); setMessage("DataGhor received your request.");
          })}
          close={() => void act("close preview", async () => {
            await api("privacy/close", { data: {}, customer: privacy.customer.id }); setPrivacy(null); setView("customers");
          })} /> : <section className="panel section-empty"><ShieldCheck size={26} aria-hidden /><h2>Choose a customer</h2>
            <p>Open privacy from a customer record to preview their consent settings.</p>
            <button type="button" className="button primary" onClick={() => show("customers")}>Browse customers</button>
          </section>)}
        {!locked && view === "deliveries" && <section className="panel all-deliveries">
          <header className="section-heading"><h2>Courier attempts</h2></header>
          {deliveries ? <DeliveryLog data={deliveries} busy={!!busy} retry={(row) => void submitDisclosures(row.customer_id, row.id)} />
            : <div className="empty"><p>Loading delivery activity…</p></div>}
        </section>}
        {connection && <footer className="storefront-footer">Synthetic data · {connection.entitlement}</footer>}
      </main>
    </div>
  </div>;
}
