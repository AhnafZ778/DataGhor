import { ArrowUpRight, Database, Fingerprint, ShieldCheck, Waypoints } from "lucide-react";
import Link from "next/link";

import { workspaces } from "@/components/workspaces";

const icons = [Database, ShieldCheck, Fingerprint, Waypoints];

export default function Overview() {
  return (
    <>
      <header className="page-heading">
        <h1>Data protection workspace</h1>
        <p>Monitor consent and restricted storage, and respond to customer data requests.</p>
        <div className="row-actions"><Link href="/sign-in" className="data-link">Sign in or register</Link></div>
      </header>
      <section aria-label="Privacy workspaces" className="workspace-grid">
        {workspaces.map(({ href, label, detail }, index) => {
          const Icon = icons[index];
          return (
            <Link className="workspace-card" key={href} href={href}>
              <span className="workspace-icon"><Icon size={22} aria-hidden /></span>
              <ArrowUpRight size={20} aria-hidden className="card-arrow" />
              <h2>{label}</h2>
              <p>{detail}</p>
            </Link>
          );
        })}
      </section>
    </>
  );
}
