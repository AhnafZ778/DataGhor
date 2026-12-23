"use client";

import { useEffect, useState } from "react";
import { api } from "../client";
import { code } from "../ui";
import s from "./walkthrough.module.css";

type Page = { customers:{id:number;name:string}[]; pages:number; page:number };

function Matches({query,page,move,current}:{
  query:string;page:number;move:(page:number)=>void;current:number|null;
}) {
  const [results,setResults]=useState<Page>();
  const [error,setError]=useState("");
  useEffect(()=>{
    const controller=new AbortController();
    const timer=setTimeout(()=>{
      api<Page>("customers?linked=1&page="+page+"&q="+encodeURIComponent(query),{signal:controller.signal})
        .then(data=>{
          if (!Array.isArray(data?.customers)) throw new Error("Customer list unavailable.");
          if (!controller.signal.aborted) setResults(data);
        }).catch((e:Error)=>{if (!controller.signal.aborted) setError(e.message);});
    },180);
    return ()=>{clearTimeout(timer);controller.abort();};
  },[query,page]);
  if (error) return <p role="alert">{error} Close and reopen the list to retry.</p>;
  if (!results) return <p role="status">Finding accounts…</p>;
  return <>
    {results.customers.length===0 && <p role="status">No matching linked accounts. Check the ID or synchronize the customer in DataGhor.</p>}
    <div>{results.customers.map(c=>
      <a key={c.id} href={"/demo?customer="+c.id+"&step=erasure"} aria-current={c.id===current?"true":undefined}>
        <strong>{code(c.id)}</strong> · {c.name}{c.id===current?" (current)":""}
      </a>)}</div>
    {results.pages>1 && <footer>
      <button disabled={results.page<=1} onClick={()=>move(results.page-1)}>Previous</button>
      <span>Page {results.page} of {results.pages}</span>
      <button disabled={results.page>=results.pages} onClick={()=>move(results.page+1)}>Next</button>
    </footer>}
  </>;
}

export function ErasureAccount({current,busy,open,toggle}:{
  current:number|null;busy:boolean;open:boolean;toggle:()=>void;
}) {
  const [query,setQuery]=useState("");
  const [page,setPage]=useState(1);
  return <section className={s.accountChoice} aria-label="Account for erasure">
    <button aria-expanded={open && !busy} disabled={busy} onClick={toggle}>
      {open?"Close account list":"Choose account"}{current?" · "+code(current):""}
    </button>
    {open && !busy && <>
      <label>Find a linked account
        <input autoFocus type="search" placeholder="Name or customer ID" maxLength={100} value={query}
          onChange={e=>{setQuery(e.target.value);setPage(1);}}/>
      </label>
      <Matches key={page+":"+query} query={query} page={page} move={setPage} current={current}/>
    </>}
  </section>;
}
