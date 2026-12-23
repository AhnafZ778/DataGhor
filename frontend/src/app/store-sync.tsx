"use client";

import { ArrowRight, CheckCircle2, Database, Pause, Play, RefreshCw, Search } from "lucide-react";
import { useEffect, useMemo, useRef, useState } from "react";
import { request } from "@/components/api";
import styles from "./store-sync.module.css";

type Scope = "all"|"future"|"selected";
export type Inventory = {
  source:string; view:string; direct:boolean; headings:string[];
  total:number; ids:number[]; checked_at:string; run:string|null; scope:Scope|"idle"; fields:string[];
  chosen:number[]; paused:boolean; target:number; synced:number; pending:number; failed:number;
  warning:string|null; heartbeat:string|null;
};
const catalogue = [
  ["full_name","Full name"], ["address","Address"], ["national_id","National ID · token"],
  ["email","Email"], ["city","City"],
];
const number = (n:number)=>n.toLocaleString("en-US");
const label = (id:number)=>"PM-"+String(id).padStart(4,"0");
function toggle<T>(list:T[], value:T) {
  return list.includes(value) ? list.filter(x=>x!==value) : [...list,value];
}

function reveal(node:HTMLElement|null) {
  node?.focus({preventScroll:true});
  node?.scrollIntoView({block:"center"});
}

export function StoreSync({inventory:v, generation, reference, enabled, started, reload}:{
  inventory:Inventory; generation:string; reference:string|null; enabled:boolean; started?:string; reload:(run?:string)=>void;
}) {
  const [editing,setEditing] = useState(false);
  const [scope,setScope] = useState<Scope>(v.scope==="idle" ? "selected" : v.scope);
  const [chosen,setChosen] = useState<number[]>(()=>{
    const id=Number(reference?.slice(3));
    return v.run ? v.chosen : v.ids.includes(id) ? [id] : [];
  });
  const fields = catalogue.filter(([key])=>v.headings.includes(key));
  const [columns,setColumns] = useState(v.run ? v.fields : v.direct ? [] :
    ["full_name","address","national_id"].filter(name=>v.headings.includes(name)));
  const excluded = fields.filter(([key])=>!columns.includes(key));
  const missing = columns.filter(key=>!v.headings.includes(key));
  const [query,setQuery] = useState("");
  const [page,setPage] = useState(0);
  const [pending,setPending] = useState("");
  const [error,setError] = useState<{action:string;message:string}>();
  const errorBox = useRef<HTMLParagraphElement>(null);
  const progressHeading = useRef<HTMLHeadingElement>(null);
  const scopeHeading = useRef<HTMLLegendElement>(null);
  const editingChanged = useRef(false);
  const refreshButton = useRef<HTMLButtonElement>(null);
  const controlButton = useRef<HTMLButtonElement>(null);

  // Move focus on deliberate actions only. The automatic polls never move it.
  useEffect(()=>{
    if (error) reveal(errorBox.current);
  },[error]);
  useEffect(()=>{
    if (started && started===v.run) reveal(progressHeading.current);
  },[started,v.run]);
  useEffect(()=>{
    if (editingChanged.current) reveal(editing ? scopeHeading.current : progressHeading.current);
    editingChanged.current=false;
  },[editing]);
  const alert = error && <p role="alert" ref={errorBox} tabIndex={-1}>{error.message}</p>;
  const matches = useMemo(()=>v.ids.filter(id=>label(id).includes(query.trim().toUpperCase())),[v.ids,query]);
  const pages = Math.max(1,Math.ceil(matches.length/8));
  const index = Math.min(page,pages-1);
  const busy = !enabled || !!pending;
  const expired = chosen.some(id=>!v.ids.includes(id));
  const canStart = !missing.length && columns.length>0 && (scope==="future" || (scope==="selected" ? chosen.length>0 && !expired : v.total>0));
  const remaining = Math.max(0,v.target-v.synced-v.pending-v.failed);
  const inactive = v.target===0 && v.scope==="selected";
  const complete = v.target>0 && v.synced===v.target;
  const checked = new Date(v.checked_at).toLocaleTimeString("en-US",{timeZone:"Asia/Dhaka",hour12:false});
  async function change(action:string) {
    setPending(action);setError(undefined);
    try {
      const route = ["start","refresh"].includes(action) ? action : v.run+"/"+action;
      const result = await request<{run?:string}>("/integration/padma/sync/"+generation+"/"+route, {
        method:"POST",body:action==="start" ? JSON.stringify({
          scope,fields:columns,ids:scope==="selected"?chosen:[],previous:v.run,
        }):undefined,
      });
      reload(result.run);
      if (action!=="start") {
        const button = action==="refresh" ? refreshButton : controlButton;
        requestAnimationFrame(()=>button.current?.focus({preventScroll:true}));
      }
    } catch(e) { setError({action,message:e instanceof Error ? e.message : "Check the current connection."}); }
    finally { setPending(""); }
  }
  return <div className={styles.wrap}>
    <div className={styles.summary}>
      <div><h2>{number(v.total)} active {v.total===1?"customer":"customers"} found</h2>
        <p>{v.source} · {fields.length} available columns · Counted at {checked} Dhaka time</p></div>
      <button className="data-button secondary" ref={refreshButton} disabled={busy} onClick={()=>change("refresh")}>
        <RefreshCw aria-hidden size={16}/>{pending==="refresh"?"Counting…":"Refresh count"}</button>
    </div>
    <details className={styles.source}>
      <summary>How was this counted?</summary>
      <p>The one-time key connects the store. A separate read-only database account can see an approved view with one row per active customer.</p>
      <p>DataGhor counts the rows and reads their customer numbers for selection. {v.direct ? "Discovery reads column names and types without sampling profile values." : "The field scanner samples up to 24 rows."} Orders and erased customers are outside this view.</p>
      <code>SELECT count(*), array_agg(customer_id ORDER BY customer_id) FROM {v.view}</code>
    </details>
    {error?.action==="refresh" && alert}
    {(!v.run || editing) ? <>
      <fieldset disabled={busy} className={styles.group}>
        <legend tabIndex={-1} ref={scopeHeading}>Which customers should DataGhor protect?</legend>
        <div className={styles.options}>
          {([
            ["selected","Selected customers","Choose by customer ID"],
            ["all","All customers",number(v.total)+" now, plus future customers"],
            ["future","New customers only","Skip everyone already here"],
          ] as const).map(([value,title,note])=>
            <label key={value} data-active={value===scope}>
              <input type="radio" name="scope" checked={scope===value} onChange={()=>setScope(value)}/>
              <span><strong>{title}</strong><small>{note}</small></span>
            </label>)}
        </div>
        {scope==="selected" && <div className={styles.picker}>
          <div className={styles.tools}>
            <label><Search aria-hidden size={16}/><input type="search" placeholder="Find PM-1204" aria-label="Search customer numbers"
              value={query} onChange={e=>{setQuery(e.target.value);setPage(0);}}/></label>
            <strong>{number(chosen.length)} selected</strong>
            <button type="button" disabled={!chosen.length} onClick={()=>setChosen([])}>Clear selection</button>
          </div>
          {chosen.length>0 && <div className={styles.chips} aria-label="Selected customers">
            {chosen.map(id=><button type="button" aria-label={"Remove "+label(id)} key={id} onClick={()=>setChosen(toggle(chosen,id))}>{label(id)} ×</button>)}
          </div>}
          {expired && <p role="alert">A customer is no longer active. Remove that ID or clear the selection.</p>}
          <div className={styles.numbers}>
            {matches.slice(index*8,index*8+8).map(id=><label key={id}>
              <input type="checkbox" checked={chosen.includes(id)} onChange={()=>setChosen(toggle(chosen,id))}/>{label(id)}
            </label>)}
          </div>
          {!matches.length ? <p>No matching customer numbers.</p> : pages>1 && <div className={styles.pager}>
            <button type="button" disabled={!index} onClick={()=>setPage(index-1)}>Previous</button>
            <span>Page {index+1} of {pages}</span>
            <button type="button" disabled={index+1>=pages} onClick={()=>setPage(index+1)}>Next</button>
          </div>}
        </div>}
      </fieldset>
      <fieldset disabled={busy} className={styles.group}>
        <legend>{v.direct ? "Which columns should DataGhor import?" : "Fields in the encrypted backup"}</legend>
        {v.direct && <p>Found in <code>{v.view}</code>. Two additional fields link and track each row: customer ID and revision number.</p>}
        <div className={styles.fields}>{fields.map(([key,title])=><label key={key}>
          <input type="checkbox" checked={columns.includes(key)} onChange={()=>setColumns(toggle(columns,key))}/>
          <span>{title}{v.direct && <code>{key}</code>}</span>
        </label>)}</div>
        {missing.length>0 && <p role="alert">Columns no longer available: {missing.join(", ")}. <button type="button" className="data-link secondary" onClick={()=>setColumns(columns.filter(key=>v.headings.includes(key)))}>Remove unavailable columns</button></p>}
        {v.direct ? <div className={styles.preview} aria-live="polite">
          <strong>Import to this computer</strong><span>{columns.length ? columns.join(", ") : "Choose at least one column"}</span>
          <strong>Skip on this import</strong><span>{excluded.map(([key])=>key).join(", ") || "No profile columns excluded"}</span>
        </div> : null}
        <p>{!v.direct && "The customer number links the copies. "}DataGhor replaces national IDs with tokens. Include full name and address for courier delivery.</p>
      </fieldset>
      {editing && <p>This replaces the automatic sync rules. Customers outside the new selection keep their earlier backups. Selected records use the new field list.</p>}
      {error?.action==="start" && alert}
      <div className={styles.actions}>
        <button className="data-button" disabled={busy || !canStart} onClick={()=>change("start")}>
          {pending==="start"?"Starting…":scope==="future"?"Watch new customers":v.direct?"Import and keep in sync":"Start synchronization"}<ArrowRight size={16} aria-hidden/>
        </button>
        <span>{scope==="future"?"0 existing":number(scope==="all"?v.total:chosen.length)+" selected"} · {columns.length} {columns.length===1?"field":"fields"}</span>
        {editing && <button className="data-button secondary" disabled={busy} onClick={()=>{editingChanged.current=true;setError(undefined);setEditing(false);}}>Cancel</button>}
      </div>
    </> : <section className={styles.progress} aria-label="Backup progress">
      <div className={styles.summary}>
        <div role="status">
          <h2 ref={progressHeading} tabIndex={-1}>{v.paused?"Sync paused":inactive?"No active customers selected":v.target===0?"Waiting for new customers":complete?"Local backup confirmed":"Synchronizing customers"}</h2>
          <p>{v.scope==="future"?"New customers only":v.scope==="all"?"All current and future customers":"Selected customers"} · {fields.filter(([key])=>v.fields.includes(key)).map(([,name])=>name).join(", ")}</p>
        </div>
        <strong>{number(v.synced)} of {number(v.target)} confirmed</strong>
      </div>
      <progress aria-label="Confirmed local backups" value={v.synced} max={Math.max(1,v.target)}/>
      <div className={styles.totals}>
        <span><CheckCircle2 aria-hidden size={16}/>{number(v.synced)} confirmed</span>
        <span>{number(v.pending)} queued</span><span>{number(remaining)} waiting</span><span>{number(v.failed)} failed</span>
      </div>
      {v.warning && <p role="alert">{v.warning}</p>}
      <p>{v.paused?"New batches are paused. Queued backups can finish." :
        inactive?"The selected customers are no longer active. Change the selection to continue." :
        !v.target?"Add a demo customer in Padma Market, then refresh the count." :
        complete?"DataGhor will keep checking for changes to these customers.":v.direct?"Padma Market identifies changed rows. DataGhor reads only the selected profile columns. Confirmation follows the encrypted local write.":"Padma Market sends the selected fields in batches. Confirmed means the local database saved the current version."}</p>
      {v.direct && <div className={styles.preview}>
        <strong>Import policy</strong><span>{v.fields.join(", ")}</span>
        <strong>Skipped by this policy</strong><span>{v.headings.filter(key=>!v.fields.includes(key)).join(", ") || "None"}</span>
      </div>}
      {error?.action!=="refresh" && alert}
      <div className="row-actions">
        <button className="data-button secondary" ref={controlButton} disabled={busy} onClick={()=>change(v.paused?"resume":"pause")}>
          {v.paused?<Play size={16} aria-hidden/>:<Pause size={16} aria-hidden/>}{v.paused?"Resume sync":"Pause sync"}
        </button>
        {(v.failed>0 || v.warning) && !v.paused && <button disabled={busy} className="data-button" onClick={()=>change("retry")}>Retry sync</button>}
        <button disabled={busy} className="data-button secondary" onClick={()=>{
          setScope(v.scope==="idle"?"selected":v.scope);setChosen(v.chosen);setColumns(v.fields);
          setPage(0);setQuery("");setError(undefined);editingChanged.current=true;setEditing(true);
        }}>Change selection</button>
        <a className="data-link secondary" href="/storage-retention"><Database aria-hidden size={16}/>View backups</a>
      </div>
    </section>}
  </div>;
}
