"use client";

import { ArrowUpRight, Check, ChevronRight, CircleAlert, CodeXml, FileDown, Fingerprint, History, LoaderCircle, Maximize2, Minimize2, PencilLine, RefreshCw, Search, Send, Trash2, Truck } from "lucide-react";
import Link from "next/link";
import { useSearchParams } from "next/navigation";
import { useCallback, useEffect, useRef, useState } from "react";

import type { Walkthrough } from "@/lib/walkthrough";
import type { Delivery } from "@/lib/db";
import { api, ApiError } from "../client";
import { StorefrontHeader } from "../storefront-header";
import { code, initials } from "../ui";
import { chapters, sceneFor, sequence, type Chapter, type Command, type Staff, type StaffResult } from "./flow";
import { FlowMap, Related, Evidence } from "./flow-map";
import { ErasureAccount } from "./erasure-account";
import { FeatureFinder } from "./features";
import s from "./walkthrough.module.css";

const icons = [Fingerprint, Truck, Send, PencilLine, FileDown, Trash2];

export function WalkthroughPage({ initial }: { initial: number | null }) {
  const [id, setId] = useState(initial);
  const [error, setError] = useState("");
  const [loading, setLoading] = useState(!initial);

  const fresh = useCallback((signal?: AbortSignal) => {
    api<{id: number | null}>("walkthrough/fresh" + (id ? "?except=" + id : ""), {signal})
      .then(({id: next}) => {
        if (signal?.aborted) return;
        if (!next) throw new Error(id ? "No other active customer is available." : "No active customers. Add a demo customer on the Customers page.");
        const url = new URL(window.location.href);
        url.searchParams.set("customer", String(next));
        window.history.replaceState(null, "", url);
        setId(next);
      })
      .catch((e: Error) => {
        if (signal?.aborted) return;
        if (e instanceof ApiError && [403,423].includes(e.status)) window.location.replace("/");
        else setError(e.message);
      })
      .finally(() => { if (!signal?.aborted) setLoading(false); });
  }, [id]);

  useEffect(() => {
    if (id) return;
    const controller = new AbortController();
    void fresh(controller.signal);
    return () => controller.abort();
  }, [id, fresh]);

  return <Walkthrough key={id} id={id} fresh={() => { setLoading(true); setError(""); void fresh(); }} loading={loading} loadError={error}/>;
}

function Walkthrough({ id, fresh, loading, loadError }: {
  id: number | null; fresh: () => void; loading: boolean; loadError: string;
}) {
  const [current, setCurrent] = useState<Walkthrough>();
  const [readError, setReadError] = useState("");
  const [failure, setFailure] = useState("");
  const [notice, setNotice] = useState("");
  const [pending, setPending] = useState<Command>();
  const [staff, setStaff] = useState<Staff>();
  const generation = useRef<string | null>(null);
  const [unverified, setUnverified] = useState<string>();
  const [language, setLanguage] = useState<"en"|"bn">("en");
  const [focus, setFocus] = useState(false);
  const [choosing,setChoosing] = useState(false);
  const [finder, setFinder] = useState(false);
  const [inspect, setInspect] = useState<"api"|"activity">();
  const header = useRef<HTMLHeadingElement>(null);
  const flight = useRef(false);
  const reader = useRef<AbortController | null>(null);
  const search = useSearchParams();
  const chapter = sequence.find(k => k === search.get("step")) ?? "protect";
  const simple = chapter === "staff" && search.get("simple") === "1";
  const priorPause = useRef<string | null>(null);
  const customer = current?.customer;
  const trace = current?.middleware;
  const locked = !!customer?.erased || trace?.account === "frozen" || trace?.account === "erased";
  const busy = !!pending || loading;
  const offline = !current?.online || !!readError || !!current.error;
  const scene = current && sceneFor(chapter, current, staff);
  const staffRevoked = chapter === "staff" && (trace ?? current?.staff_state)?.staff_access === "revoked";
  const review = staffRevoked && current ? current.dashboard : current && chapter === "staff" && staff?.result ? current.dashboard + "/?case=" + staff.request_id + "#protection" :
    customer?.subject_id && current ? current.dashboard + "/review?subject=" + encodeURIComponent(customer.subject_id) + "&queue=" + chapter : null;

  const refresh = useCallback(async () => {
    if (!id) return;
    reader.current?.abort();
    const controller = new AbortController();
    reader.current = controller;
    try {
      const result = await api<Walkthrough>("walkthrough/" + id, {signal: controller.signal});
      if (controller.signal.aborted) return;
      setCurrent(result);
      const staffState = result.middleware ?? result.staff_state;
      const installation = staffState?.store_generation;
      if (installation && generation.current && generation.current !== installation) {
        priorPause.current = null;
        setStaff(undefined);
        setNotice("");
        setFailure("");
      }
      if (installation) generation.current = installation;
      const block = staffState?.last_bulk_block;
      if (staffState?.staff_access === "revoked") {
        priorPause.current = null;
        setStaff(undefined);
        if (chapter === "staff") {
          setNotice("");
          setFailure("");
        }
      } else if (staffState?.staff_access === "active") {
        // A background tab can miss the pause entirely. Trust the server's empty counter.
        if (!block) setStaff(previous => previous?.result?.bulk_attempt ? undefined : previous);
        if (priorPause.current && chapter === "staff") {
          setNotice(block ? "" : "Staff key active again. The count restarted at zero.");
          setFailure("");
        }
        priorPause.current = null;
      }
      if (staffState?.staff_access === "paused" && block) priorPause.current = block.request_id;
      if (block && staffState?.staff_access !== "revoked") setStaff(previous => {
        if (previous?.request_id === block.request_id && previous.result) return previous;
        if (previous && !block.staff_key_revoked && !block.staff_key_paused && !previous.bulk && !simple) return previous;
        return {request_id:block.request_id, bulk:true, result:block};
      });
      setReadError("");
      if (result.last_delivery) setUnverified(old => old === result.last_delivery?.id ? undefined : old);
    } catch (error) {
      if (controller.signal.aborted) return;
      if (error instanceof ApiError && error.status === 423) {
        setCurrent(undefined);
        setChoosing(false);
        setInspect(undefined);
        setFinder(false);
        setReadError("4 of 4 blocked. All Padma Market API keys are paused. Use Reactivate key in the administrator email. This page checks automatically.");
      } else if (error instanceof ApiError && error.status === 403) {
        setCurrent(undefined);
        window.location.replace("/");
      } else setReadError(error instanceof Error ? error.message : "Could not load the live trace.");
    }
  }, [id, simple, chapter]);

  useEffect(() => {
    let timer: ReturnType<typeof setTimeout>;
    let stopped = false;
    async function poll() {
      if (!flight.current) await refresh();
      if (!stopped) timer = setTimeout(poll, 2500);
    }
    function resume() { if (!flight.current) void refresh(); }
    void poll();
    window.addEventListener("focus", resume);
    return () => { stopped = true; clearTimeout(timer); reader.current?.abort(); window.removeEventListener("focus", resume); };
  }, [refresh]);

  function select(step: Chapter) {
    if (busy) return;
    const url = new URL(window.location.href);
    url.searchParams.set("step", step);
    window.history.replaceState(null, "", url);
    setChoosing(false);
    setFinder(false);
    setFailure("");
    setNotice("");
    requestAnimationFrame(() => {
      header.current?.focus({preventScroll:true});
      if (window.innerWidth <= 820 || window.scrollY > 100) header.current?.scrollIntoView({block:"start"});
    });
  }

  async function execute(command: Command) {
    if (!current || !customer || flight.current || busy) return;
    if (command === "fresh") return fresh();
    if (command === "nextCorrection") return select("correction");
    if (command === "delivery" || command === "staff") return select(command);
    if (command === "export" && chapter === "correction") return select("export");
    if (offline || locked || command === "review") return;
    if (command === "erase" && !window.confirm("Request erasure for " + code(customer.id) + "? A reviewer must approve this request before records can be removed.")) return;
    flight.current = true;
    reader.current?.abort();
    setPending(command);
    setFailure("");
    setNotice("");
    const path = "customers/" + customer.id + "/";
    try {
      if (command === "protect") {
        await api(path + "protect", { data: {} });
      } else if (command === "send" || command === "retry") {
        const requestId = command === "retry" ? unverified ?? current.last_delivery?.id : crypto.randomUUID();
        if (!requestId) throw new Error("Select a delivery to retry.");
        setUnverified(requestId);
        const result = await api<Delivery>(path + "disclosure", { data: { request_id: requestId } });
        if (result.id !== requestId) throw new Error("The response did not match the delivery request.");
        setUnverified(undefined);
        if (command === "retry") setNotice("Rechecked request " + requestId.slice(0,8) + " using its original ID.");
      } else if (command === "masked" || command === "bulk" || command === "repeat") {
        if (command === "repeat" && !staff) return;
        const attempt = command === "repeat" && staff ? { request_id: staff.request_id, bulk: staff.bulk } : {request_id: crypto.randomUUID(), bulk: command === "bulk"};
        if (!staff?.result?.staff_key_revoked && !staff?.result?.staff_key_paused) setStaff(attempt);
        const result = await api<StaffResult>(path + "staff-export", { data: attempt });
        if (result.request_id !== attempt.request_id) throw new Error("Could not match this export to a decision.");
        setStaff({...attempt, result});
        if (command === "repeat") setNotice("Returned the original decision for " + attempt.request_id.slice(0,8) + ".");
      } else {
        await api(path + "preview", { data: {} });
        if (command === "pdf" || command === "json") {
          const row = trace?.requests.find(r => r.kind === "export");
          if (!row?.source_collected || !["approved","ready"].includes(row.status)) throw new Error("A reviewed export is required.");
          await download(command, row.id, customer.id);
          setNotice(command.toUpperCase() + " download started.");
        } else {
          let data: object = {};
          const consent = command === "grant" || command === "withdraw";
          if (consent) {
            if (!current.notice) throw new Error("The consent notice is temporarily unavailable.");
            data = { purpose: "home_delivery", granted: command === "grant", language, notice_version: current.notice.version };
          }
          if (command === "correction") {
            const image = await fetch("/demo/address-evidence.png");
            if (!image.ok) throw new Error("The synthetic evidence image could not be loaded.");
            const form = new FormData();
            form.set("field", "address");
            form.set("value", "Demo delivery address, " + customer.city + " · " + code(customer.id));
            form.set("evidence", await image.blob(), "synthetic-evidence.png");
            data = form;
          }
          if (command === "dispute") data = { correction_id: trace?.requests.find(r => r.kind === "correction")?.id };
          await api("privacy/" + (consent ? "consent" : command), { data, customer: customer.id });
        }
      }
    } catch (err) {
      if (command === "repeat" && staff?.result?.staff_key_paused && err instanceof ApiError && err.status === 401) {
        setNotice("The key is paused. DataGhor refused it before any records could leave.");
      } else if (command === "repeat" && staff?.result?.staff_key_revoked && err instanceof ApiError && err.status === 401) {
        setNotice("HTTP 401 · DataGhor rejected the revoked staff key before starting another export.");
      } else setFailure(err instanceof Error ? err.message : "This action could not be completed.");
    } finally {
      await refresh();
      flight.current = false;
      setPending(undefined);
    }
  }

  const canInspect = !!current && !busy;
  const selected = sequence.indexOf(chapter);
  return <div className={s.page} data-focus={focus || simple} data-simple={simple}>
    <a className="skip" href="#walkthrough">Skip to walkthrough</a>
    {!focus && <StorefrontHeader dashboard={current?.dashboard} online={current || readError ? !offline : undefined}>
      <Link href="/">Customers</Link>
      <Link href="/demo" aria-current="page">Live walkthrough</Link>
    </StorefrontHeader>}
    <main className={s.main} id="walkthrough" tabIndex={-1}>
      {!simple && !focus && <aside className={s.rail}>
        <h2>Live walkthrough</h2>
        <button className={s.find} onClick={() => setFinder(true)} disabled={!canInspect}><Search size={16}/>Find a feature</button>
        <nav aria-label="Walkthrough chapters">
          {sequence.map((key,i) => {
            const Icon = icons[i];
            const done = key === "protect" ? trace?.backup?.status === "synced" :
              key === "delivery" ? current?.last_delivery?.confirmed_at || current?.last_delivery?.state === "denied" :
              key === "staff" ? staff?.result : trace?.requests.some(r=>r.kind===key && ["approved","verified","ready"].includes(r.status));
            return <div key={key}>
              {(i===0 || i===3) && <p className={s.kicker}>{i===0 ? "Data protection" : "Customer rights"}</p>}
              <button className={s.chapter} aria-label={chapters[key][0]} aria-current={chapter===key?"step":undefined} disabled={busy} onClick={()=>select(key)}>
                <Icon size={18}/><span>{chapters[key][0]}</span>
                {done ? <Check className={s.done} aria-label="Outcome recorded" size={16}/> : chapter===key && <ChevronRight size={16}/>}
              </button>
            </div>;
          })}
        </nav>
      </aside>}
      <div className={s.work}>
        {!simple && <><div className={s.tools}>
          {customer && <div className={s.customer}>
            <span className={s.avatar}>{customer.erased ? "—" : initials(customer.name)}</span>
            <div><strong>{customer.erased ? "Erased customer" : customer.name}</strong>
              <small>{code(customer.id)}{customer.city && " · " + customer.city} · Synthetic customer</small></div>
          </div>}
          <div className={s.buttons}>
            {chapter!=="erasure" && <button onClick={fresh} disabled={busy} title="Switch customer" aria-label="Switch customer"><RefreshCw size={15}/><span>Switch customer</span></button>}
            <button onClick={()=>setFocus(f=>!f)} title={focus?"Exit focus mode":"Focus mode"} aria-label={focus?"Exit focus mode":"Focus mode"} aria-pressed={focus}><IconFocus active={focus}/></button>
          </div>
        </div>
        <div className={s.selector}>
          <select value={chapter} disabled={busy} aria-label="Select a chapter" onChange={e=>select(e.target.value as Chapter)}>
            {sequence.map((key,i)=><option key={key} value={key}>{i+1}. {chapters[key][0]}</option>)}
          </select>
          <button onClick={()=>setFinder(true)} disabled={!canInspect}><Search size={16}/>Find a feature</button>
        </div></>}
        <header className={s.heading}>
          {simple ? <p className={s.kicker}>Staff export demo</p> :
            <p className={s.kicker}>Chapter 0{selected+1} <span>/ 06</span> <span>·</span> {chapters[chapter][0]}</p>}
          <h1 tabIndex={-1} ref={header}>{chapters[chapter][1]}</h1>
        </header>
        {current && !offline && chapter==="erasure" && <ErasureAccount current={id} busy={busy} open={choosing} toggle={()=>setChoosing(show=>!show)}/>}
        {(loadError || readError || current?.error || (current && !current.online)) && <div role="alert" className={s.error}>
          <CircleAlert size={18}/><span>{loadError || readError || current?.error || "DataGhor is offline."} {readError && current && "Showing the last update."}</span>
          <button disabled={busy} onClick={loadError || !id ? fresh : ()=>void refresh()}>Try again</button>
        </div>}
        {!current && !readError && !loadError && <div className={s.loading} role="status"><LoaderCircle size={21}/>Loading customer…</div>}
        {current && scene && !(chapter==="erasure" && choosing) && <>
          <FlowMap simple={simple} key={chapter} chapter={chapter} scene={scene} state={current} staff={staff}
            offline={offline} locked={locked} busy={busy} pending={pending} unverified={unverified} review={review} act={execute} select={select}/>
          {failure && <p role="alert" className={s.error}>{failure}</p>}
          {notice && <p role="status" className={s.notice}>{notice}</p>}
          {simple && !staffRevoked && staff?.result?.staff_key_paused &&
            <div className={s.strip}><button disabled={busy || offline || locked} onClick={()=>execute("repeat")}>Test paused key</button></div>}
          {!simple && <><div className={s.utility}>
            <button onClick={()=>setInspect("api")}><CodeXml size={17}/>API &amp; code</button>
            <button onClick={()=>setInspect("activity")}><History size={16}/>Activity</button>
            {review && <a href={review} target="_blank" rel="noreferrer">Review this customer <ArrowUpRight size={15}/></a>}
          </div>
          {!staffRevoked && <Related chapter={chapter} state={current} staff={staff} disabled={busy || locked || offline}
            act={execute} select={select} language={language} changeLanguage={setLanguage}/>}</>}
          {inspect && <Evidence view={inspect} chapter={chapter} state={current} staff={staff} close={()=>setInspect(undefined)}/>}
          {finder && <FeatureFinder dashboard={current.dashboard} select={select} close={()=>setFinder(false)}/>}
        </>}
      </div>
    </main>
  </div>;
}

function IconFocus({active}:{active:boolean}) { return active ? <Minimize2 size={17}/> : <Maximize2 size={17}/>; }

async function download(format: "pdf" | "json", requestId: string, id: number) {
  const response = await fetch("/api/exports/" + requestId + "/" + format + "?customer=" + id, { cache: "no-store" });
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
}
