import { useState } from "react";
import { FileText, RotateCcw, ArrowRight, ArrowUpRight, Check, CircleAlert, CircleCheck, CircleStop, Clock3, Info, LoaderCircle, ShieldCheck } from "lucide-react";

import type { Walkthrough } from "@/lib/walkthrough";
import { code, humanStatus, when } from "../ui";
import { DeliveryProof } from "./delivery-proof";
import { chapters, deliveryState, fieldNames, type Chapter, type Command, type Scene, type Staff } from "./flow";
import { Illustration } from "./illustrations";
import { Sheet } from "./features";
import s from "./walkthrough.module.css";

type Context = {chapter: Chapter; state: Walkthrough; staff?: Staff};
type Actions = {act: (action: Command)=>void; select: (key: Chapter)=>void};

function Wire({state, label}: {state: "done"|"idle"|"stop"|"checking"; label:string}) {
  return <div className={s.wire} data-wire={state}>
    <span>{label}</span>
    {state==="done" && <b className={s.packet}><FileText size={17} aria-hidden/></b>}
    <i>{state==="stop" ? <CircleStop size={24}/> : state==="done" ? <Check size={17}/> : <ArrowRight size={16}/>}</i>
  </div>;
}

export function FlowMap({chapter,scene,state,staff,act,select,busy,pending,locked,offline,unverified,review,simple}: Context & Actions & {
  simple?: boolean;
  scene:Scene; busy:boolean; pending?:Command; locked:boolean; offline:boolean; unverified?:string; review:string|null;
}) {
  const [replay, setReplay] = useState(0);
  const freeze = locked && chapter!=="erasure";
  const unknown = unverified && chapter==="delivery" && !locked;
  const tone = offline || freeze || unknown || pending ? "waiting" : scene.tone;
  const blocked = tone === "blocked";
  const success = tone === "success";
  const Icon = offline ? CircleAlert : pending ? LoaderCircle : success ? CircleCheck : blocked ? CircleStop : tone==="waiting" ? Clock3 : ShieldCheck;
  const task = unknown ? "retry" : scene.action;
  const disabled = busy || offline || (locked && task!=="fresh");
  const permission = task==="grant" || task==="withdraw";
  const phase = pending ? "checking" : tone==="ready" || offline || freeze ? "idle" : "done";
  const finish = success ? "done" : blocked ? "stop" : "idle";
  const record = state.middleware?.requests.find(r=>r.kind===chapter);
  const identifier = chapter==="delivery" ? state.last_delivery?.id : chapter==="staff" ? staff?.request_id : record?.id;
  const liveStaff = state.middleware ?? state.staff_state;
  const blocks = liveStaff?.staff_access ? liveStaff.last_bulk_block?.bulk_attempt ?? 0 : staff?.result?.bulk_attempt ?? 0;
  const { receipt, granted, withdrawn, afterChoice, decision } = deliveryState(state);
  const prior = state.middleware?.delivery_decisions.find(d=>d.allowed);
  const received = prior && state.courier_events.some(e=>e.reference===prior.request_id);
  const fields = prior?.evidence?.fields.map(field=>fieldNames[field] ?? humanStatus(field)).join(" · ");
  const key = [chapter, phase, finish, identifier, replay, chapter==="delivery" && receipt?.reference].join("/");
  const first = chapter==="delivery" ? (afterChoice ? "Request" : "Consent") : chapter==="protect" ? "Profile" : "Request";
  const second = blocked ? "Stopped" : success ? (chapter==="protect" ? "Synced" : "Confirmed") : "Pending";
  const status = offline ? "Offline" : pending ? "Checking" : freeze ? "Paused" : unknown ? "Unconfirmed" :
    blocked ? "Blocked" : success ? "Confirmed" : tone==="waiting" ? "In progress" : "Ready";
  const heading = offline ? "Waiting for a live connection" : freeze ? (state.customer.erased ? "This record was erased" : "This account is frozen") :
    unknown ? "The delivery result is unconfirmed" : scene.headline;
  const message = offline ? "The walkthrough will reconnect automatically. No new actions are available yet." :
    freeze ? "Check the erasure status and acknowledgments, or use another customer." :
    unknown ? "Retry with the original request ID to avoid a duplicate release." : scene.detail;

  return <section className={s.board} data-tone={tone} aria-label="Live data flow">
    <div className={s.map}>
      <div className={s.mapHead}>
        <span className={s.flowTitle}>Data flow</span>
        {!simple && (success || blocked) && <button className={s.replay} disabled={busy} title="Replay the diagram without sending another request" onClick={()=>setReplay(n=>n+1)}>
          <RotateCcw size={14}/> Replay flow
        </button>}
        <span className={s.status}><i/>{status}</span>
      </div>
      <div className={s.path} key={key}>
        <div className={s.node}><Illustration kind="store"/>
          <div><h2>Padma Market</h2><p>{freeze ? "Changes paused" : scene.from}</p></div>
        </div>
        <Wire state={phase} label={first}/>
        <div className={s.node}><Illustration kind="gate" blocked={blocked}/>
          <div><h2>DataGhor</h2><p>{offline ? "Status unavailable" : freeze ? "Account locked" : pending ? "Checking…" : unknown ? "Awaiting result" : scene.check}</p></div>
        </div>
        <Wire state={finish} label={offline || freeze ? "Paused" : second}/>
        <div className={s.node} data-held={blocked}><Illustration kind={scene.end}/>
          <div><h2>{scene.target}</h2><p>{offline || unknown ? "Unverified" : freeze ? "No new request" : scene.outcome}</p></div>
        </div>
      </div>
      {chapter==="delivery" && afterChoice && !offline && !locked && !pending && decision && <div className={s.fieldTrail}>
        {received && fields && <span><b>{blocked ? "Earlier delivery" : "Received"}</b> {fields}</span>}
        {blocked && <span><b>This request</b> No fields released</span>}
      </div>}
      {chapter==="staff" && !offline && !locked && <ol className={s.steps+" "+s.blocks} aria-label="Blocked bulk exports on this staff key">
        {["First block","Second","Third","Pause key"].map((label,i)=>
          <li key={label} aria-current={i+1===blocks?"step":undefined} data-done={i<blocks}>
            <span>{i<blocks ? <CircleStop size={15} aria-label="Blocked"/> : i+1}</span>{label}
          </li>)}
      </ol>}
      {chapter==="delivery" && !offline && !locked && <ol aria-label="Delivery steps" className={s.steps}>
        {["Consent","Delivery","Withdrawal","New request"].map((label,i)=>{
          const at = withdrawn ? (afterChoice && decision && !decision.allowed ? 4 : 3) :
            granted ? (afterChoice && state.last_delivery?.confirmed_at ? 2 : 1) : 0;
          const done = [granted || !!receipt, !!state.middleware?.delivery_decisions.some(r=>r.allowed), withdrawn, at===4];
          return <li key={label} aria-current={i===at?"step":undefined} data-done={done[i] && i<at}>
            <span>{done[i] && i<at ? <Check size={13}/> : i+1}</span>{label}
          </li>;
        })}
      </ol>}
    </div>
    <div className={s.result}>
      <div className={s.resultText}>
        <Icon size={24} className={pending?s.spin:undefined} aria-hidden/>
        <div role="status"><h2>{pending ? "Checking the response…" : heading}</h2>
          <p>{pending ? "The map will update when the service responds." : message}</p></div>
      </div>
      {freeze ? <button className={s.cta} disabled={busy} onClick={()=>select("erasure")}>View erasure <ArrowRight size={18}/></button> :
        task==="review" && chapter==="protect" ? <a className={s.cta} href={state.dashboard} target="_blank" rel="noreferrer">{scene.label} <ArrowUpRight size={18}/></a> :
        task==="review" && review ? <a className={s.cta} href={review} target="_blank" rel="noreferrer">{scene.label} <ArrowUpRight size={18}/></a> :
        <button className={s.cta} aria-disabled={disabled || (permission && !state.notice)} data-danger={task==="erase"}
          onClick={e=>{if (e.detail<2 && !disabled && (!permission || state.notice)) act(task);}}>
          {unknown ? "Retry same request" : scene.label}<ArrowRight size={18}/>
        </button>}
    </div>
  </section>;
}

const routes: Record<Chapter, [string,string,string,string][]> = {
  protect: [["customers/{id}/protect","protect","PUT /integration/sources/{source}/customers/{subject}/protected-record","integration/protection.py · protect_source"]],
  delivery: [
    ["privacy/consent","consent","PUT /catalog-consent/permissions/home_delivery","catalog_consent/router.py · set_permission"],
    ["customers/{id}/disclosure","send","POST /partner-corrections/partners/{partner}/disclosures","partner_corrections/router.py · company_share"],
    ["customers/{id}/disclosure","confirmInInbox","GET /partner-corrections/disclosures","partner_corrections/router.py · disclosures"],
  ],
  staff: [["customers/{id}/staff-export","staffExport","POST /protection/exports","incidents.py · staff_export"]],
  correction: [["privacy/correction","requestRight","POST /partner-corrections/corrections","partner_corrections/corrections.py · submit"]],
  export: [["privacy/export","requestRight","POST /secure-access/exports","secure_access/exports.py · request_export"]],
  erasure: [["privacy/erase","requestRight","POST /storage-retention/erasures","storage_retention/router.py · request_erasure"]],
};

export function Evidence({chapter,state,staff,view,close}: Context & {view:"activity"|"api";close:()=>void}) {
  const trace = state.middleware;
  const events = [...(trace?.events ?? []),...state.courier_events].sort((a,b)=>Date.parse(b.at)-Date.parse(a.at));
  const live = chapter==="staff" ? staff?.result : chapter==="protect" ? trace?.backup :
    chapter==="delivery" ? { current_consent:trace?.delivery_consent ?? null, latest_receipt:deliveryState(state).receipt?.reference, last_decision:deliveryState(state).decision } : trace?.requests.find(row=>row.kind===chapter);
  return <Sheet title={view==="api"?"API & code":"Activity"} close={close}>
    <p>{code(state.customer.id)} · {chapters[chapter][0]}</p>
    {view==="activity" ? <>
      <p>Shop orders · {state.customer.orders}　 Courier copies · {state.customer.courier_copies}</p>
      <p>{state.customer.erased ? "Source record erased" : "Storefront scan · " + (trace?.scan ?? "No scan observed")}{trace && " · Checked " + when(trace.observed_at) + " Dhaka time"}</p>
      {events.length ? <ol className={s.timeline}>{events.map(e=><li key={e.system+e.reference+e.action+e.at}>
        <small>{e.system} · {when(e.at)}</small><strong>{e.action} · {humanStatus(e.status)}</strong><code>{e.reference}</code>
      </li>)}</ol> : <p>No events observed yet. Start with Protect record.</p>}
    </> : <>
      <p>These are the routes used by this feature. The shop calls DataGhor on the server. The browser only shows the first request.</p>
      {routes[chapter].map(([front,caller,route,handler])=><section key={caller} className={s.route}>
        <strong>Padma Market</strong>
        <code>POST /api/{front.replace("{id}", String(state.customer.id))}</code>
        <small>DataGhor-helper/lib/dataghor.ts · {caller}</small>
        <strong>DataGhor</strong>
        <code>{route.replace(" /"," /api/v1/")}</code>
        <small>backend/app/features/{handler}</small>
      </section>)}
      <h3>Latest recorded result</h3>
      {live ? <pre>{JSON.stringify(live,null,2)}</pre> : <p>No matching result observed.</p>}
    </>}
  </Sheet>;
}

export function Related({chapter,state,staff,disabled,act,select,language,changeLanguage}:Context & Actions & {
  disabled:boolean; language:"en"|"bn"; changeLanguage:(value:"en"|"bn")=>void;
}) {
  const { customer, middleware: trace, last_delivery: last } = state;
  const {granted,receipt} = deliveryState(state);
  const row = trace?.requests.find(r=>r.kind===chapter);
  const allowed = trace?.delivery_decisions.find(d=>d.allowed);
  const control = (command: Command, text: string, unavailable=false) =>
    <button disabled={disabled || unavailable} onClick={()=>act(command)}>{text}</button>;
  if (chapter!=="erasure" && (customer.erased || trace?.account==="frozen")) return null;
  if (chapter==="delivery") return <div className={s.related}>
    <div className={s.strip}>
      <span>Delivery consent <b>{granted ? "Granted" : trace?.delivery_consent===false ? "Withdrawn" : "No grant"}</b></span>
      {receipt && <span>{receipt.reference}</span>}
      {last && <span>Courier copies <b>{customer.courier_copies}</b></span>}
      {last && <a href={state.dashboard+"/?case="+last.id+"#protection"} target="_blank" rel="noreferrer">Trace {last.id.slice(0,8)} <ArrowUpRight size={14}/></a>}
      {last && control("retry","Retry same request")}
    </div>
    {!state.notice && <p role="alert">The consent notice is unavailable. Wait for it to reconnect before changing permission.</p>}
    <details className={s.more}>
      <summary>Delivery options and consent notice</summary>
      {state.notice && <><select aria-label="Consent language" value={language} disabled={disabled} onChange={e=>changeLanguage(e.target.value as "en"|"bn")}>
        <option value="en">English</option><option value="bn">বাংলা</option>
      </select><p lang={language}>{state.notice.text[language]}</p></>}
      <div className={s.strip}>{control(granted?"withdraw":"grant",granted?"Withdraw delivery consent":"Grant delivery consent",!state.notice)}
        {control("send","Send to courier")}{last && <code>{last.id}</code>}</div>
    </details>
    {!!trace?.delivery_decisions.length && <DeliveryProof dashboard={state.dashboard} decisions={trace.delivery_decisions} receipts={state.courier_events}/>}
    {allowed && <button className={s.next} onClick={()=>select("staff")}>Continue to staff exports <ArrowRight size={16}/></button>}
  </div>;
  if (chapter==="staff") return <div className={s.related}>
    {staff?.result && <div className={s.strip}><span>{staff.result.policy} · {staff.result.count} requested</span><strong>{staff.result.allowed?"Released":"Requested"} fields</strong>
      <span>{staff.result.fields.map(k=>fieldNames[k] ?? humanStatus(k)).join(" · ")}</span>
      {staff.result.staff_key_paused ? control("repeat","Test paused key") : staff.result.staff_key_revoked ? control("repeat","Test revoked key") :
        <a href={state.dashboard+"/?case="+staff.request_id+"#protection"} target="_blank" rel="noreferrer">Review {staff.request_id.slice(0,8)} in DataGhor <ArrowUpRight size={14}/></a>}
    </div>}
    {staff?.result?.reason==="Missing delivery permission" && !granted && (state.notice ?
      <details className={s.more}><summary>Delivery consent notice</summary>
        <select aria-label="Consent language" value={language} disabled={disabled} onChange={e=>changeLanguage(e.target.value as "en"|"bn")}>
          <option value="en">English</option><option value="bn">বাংলা</option>
        </select><p lang={language}>{state.notice.text[language]}</p>
      </details> : <p role="alert">Waiting for the consent notice before permission can change.</p>)}
    {!staff?.result?.staff_key_paused && !staff?.result?.staff_key_revoked && <details className={s.more}><summary>Export options</summary><p>Masked delivery asks for one order. Retrying the same request ID does not add a block.</p>
      <div className={s.strip}>{control("masked","Send masked delivery")}{(!staff?.bulk && staff) && control("bulk","Request bulk export")}{staff && control("repeat","Retry export request")}</div>
    </details>}
  </div>;
  if (chapter==="protect") return <div className={s.strip}>
    <Info size={16}/><span>Identity field <b>{trace?.backup?.tokenized ? "Tokenized" : "No token observed"}</b></span>
    <span>Source scan <b>{trace?.scan ? humanStatus(trace.scan) : "Not observed"}</b></span>
    <a href={state.dashboard+"/storage-retention"} target="_blank" rel="noreferrer">Storage &amp; retention <ArrowUpRight size={14}/></a>
  </div>;
  const events = trace?.events.filter(e=>e.reference===row?.id && e.system!=="DataGhor") ?? [];
  return <div className={s.related}>
    {chapter==="correction" && <>
      <div className={s.strip}>
        <span>Shop address <b>{customer.address || "Unavailable"}</b></span>
        {!row && <span>Proposed <b>Demo delivery address, {customer.city} · {code(customer.id)}</b></span>}
        <a href="/demo/address-evidence.png" target="_blank" rel="noreferrer">Sample evidence <ArrowUpRight size={14}/></a>
        {row?.status==="refused" && control("dispute","Dispute refusal")}
      </div>
    </>}
    {chapter==="erasure" && <div className={s.strip}><span>Shop orders <b>{customer.orders}</b></span><span>Courier copies <b>{customer.courier_copies}</b></span></div>}
    {row && <div className={s.strip}><span>Request <b>{row.id.slice(0,8)}</b> · {humanStatus(row.status)}</span>
      {events.map(e=><span key={e.system+e.action}>{e.system} <b>{e.status}</b></span>)}
      {chapter==="export" && row.source_collected && ["approved","ready"].includes(row.status) && control("json","Download JSON")}
      {chapter==="correction" && row.status==="approved" && control("correction","Request address correction")}
    </div>}
  </div>;
}
