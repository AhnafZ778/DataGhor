"use client";

import { Check, Copy, Database, KeyRound, ShieldCheck, Store } from "lucide-react";
import Link from "next/link";
import { useEffect, useRef, useState } from "react";
import { request, requestNoContent } from "@/components/api";
import type { Snapshot as Overview } from "./page";
import { shopPort } from "./journey";
import { StoreSync, type Inventory } from "./store-sync";
import styles from "./connection.module.css";

type Invitation = { key:string; generation:string; expires_at:string };
type Snapshot = {
  overview:Overview;
  paused_case_id?:string|null;
  inventory:Inventory|null;
  state:"connected"|"waiting"|"expired"|"disconnected"|"disabled";
  generation:string|null; reference:string|null; linked:number; findings:number|null;
  record:null|{version:number; status:string; fields:string[]};
};
const path = "/integration/padma";

export function Connection({showOverview}:{showOverview:(data:Overview)=>void}) {
  const [snapshot,setSnapshot] = useState<Snapshot>();
  const [invitation,setInvitation] = useState<Invitation>();
  const [visible,setVisible] = useState(false);
  const [copied,setCopied] = useState(false);
  const [confirm,setConfirm] = useState(false);
  const [busy,setBusy] = useState(false);
  const [started,setStarted] = useState<string>();
  const [refresh,setRefresh] = useState(0);
  const [delayed,setDelayed] = useState(false);
  const [error,setError] = useState("");
  const input = useRef<HTMLInputElement>(null);

  useEffect(()=>{
    if (busy) return;
    const abort = new AbortController();
    let timer:ReturnType<typeof setTimeout>;
    async function load(){
      try {
        const data = await request<Snapshot>(path,{signal:abort.signal});
        if (abort.signal.aborted) return;
        setSnapshot(data);
        showOverview(data.overview);
        setDelayed(false);
        setInvitation(previous=>data.state==="waiting" && previous?.generation===data.generation ? previous : undefined);
      } catch { if (!abort.signal.aborted) setDelayed(true); }
      if (!abort.signal.aborted) timer=setTimeout(load,1600);
    }
    void load();
    return ()=>{abort.abort(); clearTimeout(timer);};
  },[busy,showOverview,refresh]);

  async function act(revoke:boolean) {
    setBusy(true); setError(""); setCopied(false); setVisible(false);
    try {
      if (revoke) {
        await requestNoContent(path+"/"+snapshot?.generation,{method:"DELETE"});
        setInvitation(undefined);
      } else {
        const data = await request<Invitation>(path+"/invite",{method:"POST"});
        setInvitation(data);
      }
      setConfirm(false);
      const current = await request<Snapshot>(path);
      setSnapshot(current);
      showOverview(current.overview);
    } catch (e) { setError(e instanceof Error ? e.message : "Try again."); }
    finally { setBusy(false); }
  }

  const connected=snapshot?.state==="connected";
  const waiting=snapshot?.state==="waiting";
  const record=snapshot?.record;
  const frozen=snapshot?.paused_case_id;
  const synced=record?.status==="synced";
  const ref=snapshot?.reference;
  const revoked=snapshot?.state==="disabled";
  const ready=snapshot && !delayed && !busy;
  const shop="http://localhost:"+shopPort(typeof window==="undefined"?"":window.location.port);
  return <section className={styles.wrap} aria-label="Padma Market integration">
    <div className={styles.top}>
      <div><p className={styles.context}>Company admin · Live connection</p>
        <h1>{frozen ? "Padma Market API access paused" : connected ? "Padma Market connected" : waiting ? "Waiting for Padma Market" :
          revoked ? "Company key revoked" : "Connect Padma Market"}</h1></div>
      <Link className="data-link secondary" href="/secure-access">API keys</Link>
    </div>
    <div className={styles.route} data-live={connected && !frozen} data-synced={connected && !frozen && synced} role="status">
      <div><Store aria-hidden/><strong>Padma Market</strong>
        <span>{frozen ? "All four keys paused" : connected ? (snapshot.inventory?.direct ? snapshot.inventory.source : "Key verified") : waiting ? "Key issued" : "No active connection"}</span></div>
      <i aria-hidden/>
      <div><ShieldCheck aria-hidden/><strong>DataGhor</strong>
        <span>{snapshot?.inventory ? snapshot.inventory.total.toLocaleString("en-US")+" found" : snapshot ? snapshot.linked.toLocaleString("en-US")+" linked "+(snapshot.linked===1?"customer":"customers") : "Checking…"}</span></div>
      <i aria-hidden/>
      <div><Database aria-hidden/><strong>Local backup</strong>
        <span>{record ? (connected ? "" : "Previous · ")+ref+" · v"+record.version+" · "+record.status : snapshot?.inventory?.run ? ref ? ref+" · waiting" : "Watching for new customers" : connected ? "Awaiting selection" : "No selection"}</span></div>
    </div>
    {delayed && <p role="alert">Connection check unavailable. These are the last known results. Retrying…</p>}
    {error && <p role="alert">{error}</p>}
    {snapshot && (connected || revoked ? <>
      {frozen ? <p role="alert">Four blocked bulk exports paused this connection. Use Reactivate key in the administrator email to resume.{" "}
        <a className="data-link secondary" href={"/?case="+frozen+"#protection"}>Open case in DataGhor</a></p> :
      connected && snapshot.inventory && snapshot.generation ?
        <StoreSync key={snapshot.generation+":"+(snapshot.inventory.run ?? "new")} inventory={snapshot.inventory}
          generation={snapshot.generation} reference={ref ?? null} enabled={!!ready}
          started={started} reload={run=>{if(run)setStarted(run);setRefresh(n=>n+1);}}/> :
        <p role="alert">{connected ? "Reconnect to count the store with the new sync controls." : "Finish revoking access before reconnecting."}</p>}
      {record && <p>{ref} · {record.fields.map(f=>f === "national_id" ? "national ID" : f.replaceAll("_"," ")).join(", ")}. {synced ? "Version "+record.version+" confirmed in the local demo database." : "Check the backup status in Storage & retention."}</p>}
      <div className="row-actions">
        <Link className="data-link secondary" href="/catalog-consent">Review {snapshot.findings ?? ""} scanned fields</Link>
        <a href={shop} target="_blank" rel="noreferrer" className="data-link secondary">Open Padma Market ↗</a>
        {!confirm && <button className="data-button danger" disabled={!ready} onClick={()=>setConfirm(true)}>Revoke connection</button>}
      </div>
      {confirm && <div className={styles.confirm}><p>Stop new company, staff, courier and SMS requests? Existing backups and history will remain.</p>
        <div className="row-actions"><button disabled={!ready} className="data-button danger" onClick={()=>act(true)}>Revoke all four keys</button>
        <button className="data-button secondary" onClick={()=>setConfirm(false)}>Cancel</button></div></div>}
    </> : <>
      {snapshot.state==="expired" && <p role="alert">The key expired. Generate a new one.</p>}
      <p>{waiting ? "Paste this key into Padma Market on the Customers page. It expires after 10 minutes and works once." :
        "Connect with a one-time key to discover active customers and columns. Choose what to import before any backup is created."}</p>
      {waiting && invitation && <div className={styles.copy}>
        <input ref={input} type={visible?"text":"password"} aria-label="One-time connection key" autoComplete="off" readOnly value={invitation.key} onFocus={e=>e.target.select()}/>
        <button className="data-button" disabled={!ready} onClick={async()=>{
          try {await navigator.clipboard.writeText(invitation.key);setCopied(true);setError("");}
          catch {setVisible(true); input.current?.focus();input.current?.select();setError("Copy unavailable. Select the key and copy it manually.");}
        }}>{copied?<Check size={17}/>:<Copy size={17}/>}{copied?"Copied":"Copy key"}</button>
        <button className="data-button secondary" onClick={()=>setVisible(!visible)}>{visible?"Hide":"Show"} key</button>
      </div>}
      <div className="row-actions">
        <button className={waiting?"data-button secondary":"data-button"} disabled={!ready} onClick={()=>act(false)}>
          <KeyRound size={16} aria-hidden/>{waiting?"Replace key":"Generate connection key"}</button>
        {waiting && <button className="data-button secondary" disabled={!ready} onClick={()=>act(true)}>Cancel key</button>}
        <a href={shop} target="_blank" rel="noreferrer" className="data-link secondary">Open Padma Market ↗</a>
      </div>
      {waiting && !invitation && <p>Only the tab that issued this key can copy it. Replacing the key cancels the previous one.</p>}
    </>)}
  </section>;
}
