import { ArrowRight, ArrowUpRight, ClipboardCheck, FileCheck2, PackageCheck, ShieldCheck, ShieldX, Store } from "lucide-react";
import { useSyncExternalStore } from "react";
import { useSession } from "@/components/session";
import styles from "./journey.module.css";

function subscribe() { return () => {}; }
function pairedHost() {
  return ["localhost", "127.0.0.1"].includes(location.hostname) && ["13000","14000","14001","14002","14003"].includes(location.port);
}

export function shopPort(port:string) {
  const ports: Record<string, string> = { "14001": "3003", "14002": "3004", "14003": "3005" };
  return ports[port] ?? "3002";
}

export function ShopLink({ reference, step }: {reference?:string|null; step?:string}) {
  const paired = useSyncExternalStore(subscribe, pairedHost, () => false);
  const {demoEnabled,pairing} = useSession();
  const hosted = process.env.NEXT_PUBLIC_HELPER_ORIGIN;
  if ((!paired && !hosted) || !demoEnabled) return null;
  const id = reference?.match(/^PM-(\d{4})$/)?.[1];
  const href = (hosted ? hosted + "/demo" : "http://" + location.hostname + (pairing ? ":"+shopPort(location.port)+"/demo" : ":3001/demo")) + (id ? "?customer=" + Number(id) + "&step=" + step : "");
  return <a className={styles.return} href={href}>{id ? "Return to this customer" : "Open live walkthrough"} <ArrowUpRight size={16} aria-hidden/></a>;
}

type Point = {title:string; note:string};
export function Journey({start,check,end,status}: {
  start:Point; check:Point; end:Point; status:"waiting"|"approved"|"blocked";
}){
  const Gate = status==="blocked" ? ShieldX : status==="approved" ? ShieldCheck : ClipboardCheck;
  const Result = status==="approved" ? PackageCheck : FileCheck2;
  return <div className={styles.route} data-status={status}>
    <div><Store size={24} aria-hidden/><div><strong>{start.title}</strong><span>{start.note}</span></div></div>
    <ArrowRight size={18} aria-hidden/>
    <div><Gate size={24} aria-hidden/><div><strong>{check.title}</strong><span>{check.note}</span></div></div>
    <ArrowRight size={18} aria-hidden/>
    <div><Result size={24} aria-hidden/><div><strong>{end.title}</strong><span>{end.note}</span></div></div>
  </div>;
}
