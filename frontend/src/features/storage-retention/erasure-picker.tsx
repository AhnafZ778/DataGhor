"use client";

import { Check, ChevronRight, Search, UserRound } from "lucide-react";
import { useEffect, useRef, useState } from "react";
import { request } from "@/components/api";
import { useRead } from "@/components/feature";
import { Badge } from "./record-panel";
import type { Erasure } from "./types";
import styles from "./styles.module.css";

const path = "/storage-retention/demo-erasure-accounts";
export type Account = { id:string; reference:string; name:string|null; status:string|null };

function Results({ query, page, choose, move }: {
  query:string; page:number; choose:(a:Account)=>void; move:(page:number)=>void;
}) {
  const {data, error, reload} = useRead<Account[]>(path+"?q="+encodeURIComponent(query)+"&page="+page,true);
  if (error) return <p role="alert">{error} <button className={styles.button} onClick={reload}>Retry</button></p>;
  if (!data) return <p role="status">Finding accounts…</p>;
  return <>
    {!data.length && <p role="status">No matching accounts. Try a different name or customer ID.</p>}
    <div className={styles.accounts}>
      {data.slice(0,6).map(a=><button key={a.id} type="button" onClick={()=>choose(a)}>
        <UserRound size={17} aria-hidden/>
        <span><strong>{a.reference}</strong>{a.name && a.reference.startsWith("PM-") && <small>{a.name}</small>}
          {a.status && <Badge status={a.status}/>}</span>
        <ChevronRight size={16} aria-hidden/>
      </button>)}
    </div>
    {(page>1 || data.length>6) && <div className={styles.foot}>
      <button className={styles.button} disabled={page===1} onClick={()=>move(page-1)}>Previous</button>
      <span className={styles.muted}>Page {page}</span>
      <button className={styles.button} disabled={data.length<=6} onClick={()=>move(page+1)}>Next</button>
    </div>}
  </>;
}

function Directory({ choose }: { choose:(account:Account)=>void }) {
  const [query,setQuery] = useState("");
  const [page,setPage] = useState(1);
  const [term,setTerm] = useState("");
  useEffect(()=>{
    const timer=setTimeout(()=>setTerm(query.trim()),180);
    return ()=>clearTimeout(timer);
  },[query]);
  return <div className={styles.form}>
    <label>Find a demo account
      <input type="search" autoFocus placeholder="Name or customer ID, e.g. PM-1204" maxLength={120}
        value={query} onChange={e=>{setQuery(e.target.value);setPage(1);}}/>
    </label>
    <p className={styles.muted}>Only linked Padma Market customers and the sample account appear here.</p>
    {term===query.trim() && <Results key={page+":"+term} query={term} page={page} choose={choose} move={setPage}/>}
  </div>;
}

export function ErasurePicker({open, account, select, reviewer, busy, current, refresh}:{
  open:boolean; account:Account|null; select:(a:Account|null,open?:boolean)=>void; reviewer:boolean; busy:boolean;
  current?:Erasure[]; refresh:()=>void;
}) {
  const [sending,setSending] = useState(false);
  const [error,setError] = useState("");
  const [submitted,setSubmitted] = useState<Erasure>();
  const result=useRef<HTMLParagraphElement>(null);
  const target=useRef<HTMLHeadingElement>(null);
  const locked=sending || busy;
  const status=reviewer && current && (!submitted || current.some(r=>r.id===submitted.id)) ? current.find(r=>r.status!=="refused")?.status :
    submitted?.status ?? account?.status;
  useEffect(()=>{if(account) target.current?.focus();},[account]);
  useEffect(()=>{if(error || submitted) result.current?.focus();},[error,submitted]);

  function change(next:Account|null,showList=false) {
    setSubmitted(undefined);setError("");select(next,showList);
  }

  async function submit() {
    if (!account || locked || status) return;
    setSending(true);setError("");
    try {
      const response=await request<Erasure>(path+"/"+account.id,{
        method:"POST",body:JSON.stringify({reference:account.reference}),
      });
      setSubmitted(response);
      refresh();
    } catch(e) {setError(e instanceof Error?e.message:"Check the account and try again.");}
    finally {setSending(false);}
  }

  return <div className={styles.picker}>
    {!account ? <>
      <div className={styles.heading}>
        <p className={styles.hint}>Choose one account to request erasure or check an existing request.</p>
        <button id="choose-erasure-account" type="button" className={styles.button+" "+styles.primary} disabled={locked}
          aria-expanded={open} onClick={()=>select(null,!open)}><Search size={15} aria-hidden/>{open?"Close search":"Choose account"}</button>
      </div>
      {open && <Directory choose={a=>change(a)}/>}
    </> : <div className={styles.form}>
      <div className={styles.foot}>
        <h3 ref={target} tabIndex={-1}>{account.reference}{(!status || status==="pending_review") && account.reference.startsWith("PM-") && account.name && " · "+account.name}</h3>
        {status && <Badge status={status}/>}
      </div>
      {!status && <p>Submit this account for review? Approval can permanently erase its records and linked copies.</p>}
      {submitted && status==="pending_review" && <p ref={result} tabIndex={-1} role="status"><Check size={16} aria-hidden/> Request recorded for {account.reference}.
        {reviewer ? " Review the request below." : " A compliance reviewer must decide."}</p>}
      {error && <p ref={result} tabIndex={-1} role="alert">{error}</p>}
      <div className={styles.foot}>
        {!status && <button className="data-button danger" disabled={locked || (reviewer && !current)}
          onClick={()=>void submit()}>{sending?"Submitting…":<>Request erasure for <span>{account.reference}</span></>}</button>}
        {status==="pending_review" && !reviewer && account.reference.startsWith("PM-") &&
          <a href={"/review?queue=erasure&subject="+account.id} className="data-link">Open reviewer session</a>}
        {status==="pending_review" && !reviewer && !account.reference.startsWith("PM-") &&
          <p>Choose Compliance reviewer in the role menu to decide this request.</p>}
        <button className={styles.button} disabled={locked} onClick={()=>change(null,true)}>Change account</button>
        <button className={styles.button} disabled={locked} onClick={()=>change(null)}>{status?"Clear selection":"Cancel"}</button>
      </div>
    </div>}
  </div>;
}
