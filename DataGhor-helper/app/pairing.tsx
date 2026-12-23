"use client";

import { ArrowRight, Cloud, Database, KeyRound, Unplug, LoaderCircle, ShieldCheck } from "lucide-react";
import Link from "next/link";
import { useState } from "react";
import type { RecordStatus } from "@/lib/dataghor";
import { api } from "./client";
import { code } from "./ui";
import styles from "./pairing.module.css";

export type Pairing = {
  source?: "prisma"|"rehearsal"|null;
  state:"frozen"|"disconnected"|"connected"|"unavailable"|"revoked";
  connectionId?:string; scope?:string; paused?:boolean; id?:number; record?:RecordStatus|null; erased?:boolean;
};

export function PairPanel({pairing:p, dashboard, id, name, refresh}: {
  pairing:Pairing; dashboard:string; id?:number; name?:string; refresh:()=>void;
}) {
  const [key,setKey] = useState("");
  const [progress,setProgress] = useState("");
  const [error,setError] = useState("");
  const connected = p.state==="connected";
  const synced = p.record?.status==="synced";
  const selected = connected ? p.id : id;
  async function run(action:"connect"|"disconnect") {
    if (action==="disconnect" && !window.confirm("Disconnect Padma Market from DataGhor? This revokes all four keys for this connection. Saved records stay in place. You’ll need a new connection key to reconnect.")) return;
    setError("");
    try {
      if (action==="disconnect") {
        setProgress("Disconnecting Padma Market…");
        await api("connection/disconnect",{data:{connectionId:p.connectionId}});
        setKey("");
      }
      if (action==="connect") {
        setProgress("Checking key and scanning customer fields…");
        await api("connection",{data:{key,customer:id}});
        setKey("");
      }
    } catch(e) {
      setError(e instanceof Error ? e.message : "The connection could not be verified.");
    } finally {setProgress(""); refresh();}
  }

  if (p.state==="frozen") return <section className={"panel "+styles.wrap} role="status">
    <div className={styles.content}>
      <p className={styles.caption}><KeyRound size={16} aria-hidden/>4 blocked bulk exports</p>
      <h1>Padma Market access paused</h1>
      <p>Customer changes, protection, sync and deliveries are locked. The company admin must click <strong>Reactivate key</strong> in the latest warning email. This page checks automatically.</p>
      <a className="button secondary" href={dashboard} target="_blank" rel="noreferrer">Open DataGhor ↗</a>
    </div>
  </section>

  return <section className={"panel "+styles.wrap} aria-label="Connect to DataGhor">
    <div className={styles.content}>
      <p className={styles.caption}><KeyRound size={16} aria-hidden/> DataGhor integration</p>
      <h1>{p.state==="revoked" ? "Access revoked" : p.state==="unavailable" ? "Connection unavailable" :
        connected ? "Padma Market connected" : "Connect Padma Market"}</h1>
      {p.state==="revoked" && <p>New transfers are paused. Generate a fresh key in DataGhor to reconnect.</p>}
      {p.state==="unavailable" ? <p>Checking again automatically. Protected transfers are paused.</p> :
        connected ? <p>{p.paused ? "Sync paused in DataGhor. Already queued backups may finish." :
          (!p.scope || p.scope==="idle") ? "Open DataGhor to see the customer count and choose which records to back up." :
          !p.id ? "Waiting for new customers. Add a demo customer below and watch DataGhor." :
          p.erased ? "This customer was erased." : "Match "+code(p.id)+" and the version on the DataGhor overview."}</p> :
          <p>{p.source ? "Connecting shares the count, active customer IDs and column names. Choose which profile values to import in DataGhor." :
            "Connecting lets DataGhor count active customers and scan fields. You choose what to back up in DataGhor."}</p>}
      {!connected && p.state!=="unavailable" && <form className={styles.form} onSubmit={e=>{e.preventDefault();void run("connect");}}>
        <label>One-time key from <a href={dashboard} target="_blank" rel="noreferrer">DataGhor Overview ↗</a>
          <input type="password" placeholder="Paste connection key" autoComplete="off" required maxLength={128}
            value={key} disabled={!!progress} onChange={e=>{setKey(e.target.value);setError("");}}/>
        </label>
        <button className="button primary" disabled={!id || !!progress || !key.trim()}>Connect to DataGhor <ArrowRight size={16} aria-hidden/></button>
      </form>}
      {connected && <div className={styles.form}>
        {!p.erased && <>
        <a href={dashboard} target="_blank" rel="noreferrer" className={"button "+(synced?"secondary":"primary")}>
          {p.scope && p.scope!=="idle" ? "Check DataGhor ↗" : "Choose data in DataGhor ↗"}</a>
        {id && <Link className="button secondary" href={"/demo?customer="+id+"&step=staff&simple=1"}>Staff export demo <ArrowRight size={16} aria-hidden/></Link>}
        {synced && <Link className="button primary" href={"/demo?customer="+p.id}>Follow this customer <ArrowRight size={16} aria-hidden/></Link>}
        </>}
        {process.env.NEXT_PUBLIC_CLASSROOM === "1" ?
          <a className="button secondary" href={dashboard}>Revoke connection in DataGhor ↗</a> :
          <button type="button" className="button secondary" disabled={!!progress}
            onClick={()=>run("disconnect")}><Unplug size={16} aria-hidden/>Disconnect DataGhor</button>}
      </div>}
      {progress && <p className={styles.busy} role="status"><LoaderCircle size={18} aria-hidden/>{progress}</p>}
      {error && <p role="alert" className={styles.error}>{error}</p>}
    </div>
    <div className={styles.steps} role="status">
      {p.source && <div data-ok={true}><Cloud aria-hidden/><div><strong>{p.source==="prisma" ? "Prisma Postgres" : "Local PostgreSQL rehearsal"}</strong>
        <span>Source · Customers and orders</span></div></div>}
      <div><Database aria-hidden/><div><strong>{selected ? code(selected) : "Customer directory"}</strong>
        <span>{connected ? "Padma Market" : name || "Use the customer directory below"}</span></div></div>
      <div data-ok={synced}><ShieldCheck aria-hidden/><div><strong>DataGhor · Local copy</strong>
        <span>{p.record ? "Version "+p.record.version+" · "+p.record.status : connected ? p.erased ? "Erased" : p.scope ? "Waiting for record" : "Awaiting selection" : "No active connection"}</span></div></div>
    </div>
  </section>;
}
