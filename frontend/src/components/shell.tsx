"use client";

import { ArrowDownUp, Database, Fingerprint, Home, ShieldCheck, Waypoints } from "lucide-react";
import Link from "next/link";
import { usePathname } from "next/navigation";
import { useState, type ReactNode } from "react";

import { roles, useSession, type Role } from "./session";
import { workspaces } from "./workspaces";

const icons = [Database, ShieldCheck, Fingerprint, Waypoints];

export function Shell({ children }: { children: ReactNode }) {
  const pathname = usePathname();
  const { actor, loading, selectRole, signOut, demoEnabled } = useSession();
  const [error, setError] = useState("");
  const [switching, setSwitching] = useState(false);
  const selected = workspaces.find(({ href }) => pathname.startsWith(href));

  async function changeRole(role: string) {
    setError("");
    setSwitching(true);
    try {
      if (role) await selectRole(role as Role);
      else await signOut();
    } catch (err) {
      setError(err instanceof Error ? err.message : "The role could not be changed.");
    } finally {
      setSwitching(false);
    }
  }

  return (
    <div className="app-shell">
      <a className="skip-link" href="#main-content">Skip to content</a>
      <aside className="sidebar">
        <Link className="brand" href="/">
          <span className="brand-icon"><ShieldCheck size={22} aria-hidden /></span>
          <span>DataGhor</span>
        </Link>
        <nav aria-label="Workspace">
          <Link className="nav-link" href="/" aria-current={pathname === "/" ? "page" : undefined}><Home size={17} aria-hidden /> Overview</Link>
          {workspaces.map(({ href, label }, index) => {
            const Icon = icons[index];
            return <Link key={href} href={href} className="nav-link" aria-current={selected?.href === href ? "page" : undefined}><Icon size={17} aria-hidden /> {label}</Link>;
          })}
        </nav>
      </aside>
      <div className="workspace">
        <header className="topbar">
          <span className="topbar-label">{actor?.demo ? "Local demo" : "Workspace"}</span>
          {demoEnabled ? <label className="role-control">
            <ArrowDownUp size={15} aria-hidden />
            <span className="sr-only">Demo role</span>
            <select value={actor?.role ?? ""} disabled={loading || switching} onChange={(event) => void changeRole(event.target.value)}>
              <option value="">Choose a demo role</option>
              {Object.entries(roles).map(([role, label]) => <option key={role} value={role}>{label}</option>)}
            </select>
          </label> : actor ? <button className="data-button secondary" onClick={() => void changeRole("")}>Sign out</button> : <Link href="/sign-in" className="data-link secondary">Sign in</Link>}
        </header>
        <main className="main-content" id="main-content" tabIndex={-1}>
          {error && <p className="alert error" role="alert">{error}</p>}
          {children}
        </main>
      </div>
    </div>
  );
}
