import { ArrowRight, ArrowUpRight, Search, X } from "lucide-react";
import { useEffect, useRef, useState, type ReactNode } from "react";

import { chapters, type Chapter } from "./flow";
import { topics } from "./topics";
import s from "./walkthrough.module.css";

export function Sheet({title, children, close}: {title: string; children: ReactNode; close: ()=>void}) {
  const dialog = useRef<HTMLDialogElement>(null);
  useEffect(()=>{
    const el = dialog.current!;
    const trigger = document.activeElement;
    el.showModal();
    el.querySelector("input")?.focus();
    return ()=>{
      el.close();
      if (trigger instanceof HTMLElement && trigger.isConnected) trigger.focus({preventScroll:true});
    };
  },[]);
  return <dialog ref={dialog} className={s.sheet} aria-labelledby="sheet-title"
    onKeyDown={e=>{if (e.key==="Escape") {e.preventDefault(); close();}}}
    onCancel={close} onClick={event=>{ if (event.target===dialog.current) close(); }}>
    <div>
      <header><h2 id="sheet-title">{title}</h2>
        <button onClick={close} aria-label="Close"><X size={21}/></button>
      </header>
      {children}
    </div>
  </dialog>;
}

export function FeatureFinder({dashboard,select,close}:{dashboard:string; select:(step:Chapter)=>void; close:()=>void}) {
  const [query,setQuery] = useState("");
  const results = topics.filter(t=>query.toLowerCase().trim().split(/\s+/).every(q=>
    [t.title,t.question,t.tip,t.source,t.route].join(" ").toLowerCase().includes(q)));
  return <Sheet title="Find a feature" close={close}>
    <label className={s.search}><Search size={18}/>
      <input type="search" aria-label="Search features" value={query} onChange={e=>setQuery(e.target.value)} placeholder="Try consent, ID, Supabase or OTP"/>
    </label>
    <p role="status">{results.length ? results.length + (results.length===1 ? " matching feature" : " matching features") : "No match. Try a shorter name or clear the search."}</p>
    <div key={query} className={s.topics}>
      {results.map(t=>{
        const step = t.target as Chapter;
        return <details key={t.title} open={results.length === 1} name="topic">
          <summary>{t.title}</summary>
          <h3>{t.question}</h3>
          <p>{t.tip}</p>
          <code>{t.route}</code><code>backend/app/features/{t.source}</code>
          {t.target.startsWith("/") ? <a href={dashboard + t.target} target="_blank" rel="noreferrer">Open DataGhor <ArrowUpRight size={16}/></a>
            : <button onClick={()=>select(step)}>Show {chapters[step][0].toLowerCase()} <ArrowRight size={16}/></button>}
        </details>;
      })}
    </div>
  </Sheet>;
}
