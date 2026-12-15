"use client";

import { ArrowDownUp, ChevronRight, ClipboardCheck, Database, Fingerprint, Home, ShieldCheck, Waypoints } from "lucide-react";
import Link from "next/link";
import { usePathname } from "next/navigation";
import { useState, type ReactNode } from "react";

import { companyDemoRoles, isCompanyDemoRole, roles, useSession } from "./session";
import { workspaces } from "./workspaces";

const icons = [Database, ShieldCheck, Fingerprint, Waypoints];

export function Shell({ children }: { children: ReactNode }) {
  const pathname = usePathname();
  const { actor, loading, selectRole, restoreAccount, signOut, demoEnabled } = useSession();
  const [error, setError] = useState("");
  const [switching, setSwitching] = useState(false);
  const selected = workspaces.find(({ href }) => pathname.startsWith(href));
  const reviewPage = pathname === "/review";
  const currentPage = selected?.label ?? ({
    "/": "Overview", "/review": "Walkthrough review", "/references": "Control references", "/sign-in": "Account",
  } as Record<string, string>)[pathname] ?? "Workspace";
  const sessionChoice = actor?.demo && isCompanyDemoRole(actor.role) ? actor.role : "";

  async function changeSession(action: () => Promise<void>) {
    setError("");
    setSwitching(true);
    try {
      await action();
    } catch (err) {
      setError(err instanceof Error ? err.message : "The session could not be changed.");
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
          <span>DataGhor<small>Privacy operations</small></span>
        </Link>
        <nav aria-label="Workspace">
          <Link className="nav-link" href="/" aria-current={pathname === "/" ? "page" : undefined}><Home size={17} aria-hidden /> Overview</Link>
          {reviewPage && <span className="nav-link" aria-current="page"><ClipboardCheck size={17} aria-hidden /> Walkthrough review</span>}
          {workspaces.map(({ href, label, roles: visibleTo }, index) => {
            if (!actor || !visibleTo.includes(actor.role)) return null;
            const Icon = icons[index];
            return <Link key={href} href={href} className="nav-link" aria-current={selected?.href === href ? "page" : undefined}><Icon size={17} aria-hidden /> {label}</Link>;
          })}
        </nav>
      </aside>
      <div className="workspace">
        <header className="topbar">
          <div className="topbar-path">
            <span className="topbar-label">{actor?.demo || demoEnabled && !actor ? "Local demo" : "Workspace"}</span>
            <ChevronRight size={14} aria-hidden />
            <span>{currentPage}</span>
          </div>
          <div className="row-actions">
            {demoEnabled && <label className="role-control">
              <ArrowDownUp size={15} aria-hidden />
              <span className="visually-hidden">Demo role</span>
              <select value={sessionChoice} disabled={loading || switching} onChange={(event) => {
                const role = event.currentTarget.value;
                if (isCompanyDemoRole(role)) void changeSession(() => selectRole(role));
              }}>
                <option value="" disabled>Choose a company role</option>
                {companyDemoRoles.map((role) => <option key={role} value={role}>{roles[role]}</option>)}
              </select>
            </label>}
            {actor?.demo && actor.can_return_to_account &&
              <button className="data-button secondary" disabled={switching} onClick={() => void changeSession(restoreAccount)}>Return to my account</button>}
            {actor &&
              <button className="data-button secondary" disabled={switching} onClick={() => void changeSession(signOut)}>Sign out</button>}
            {!actor &&
              <Link href="/sign-in" className="data-link secondary">Sign in</Link>}
          </div>
        </header>
        <main className="main-content" id="main-content" tabIndex={-1}>
          {error && <p className="alert error" role="alert">{error}</p>}
          <div className="route-content" key={pathname}>{children}</div>
        </main>
      </div>
    </div>
  );
}
