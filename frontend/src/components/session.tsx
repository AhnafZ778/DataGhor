"use client";

import { createContext, useContext, useEffect, useState, type ReactNode } from "react";

import { request, requestNoContent } from "./api";

export const roles = {
  compliance_officer: "Compliance reviewer",
  customer: "Customer",
  company_developer: "Company admin",
  partner_vendor: "Partner vendor",
  system_admin: "System administrator",
};
export type Role = keyof typeof roles;
export const companyDemoRoles = ["company_developer", "compliance_officer"] as const satisfies readonly Role[];
type CompanyDemoRole = typeof companyDemoRoles[number];

export function isCompanyDemoRole(value: string): value is CompanyDemoRole {
  return companyDemoRoles.some((role) => role === value);
}

export type Actor = {
  actor_id: string;
  role: Role;
  company_id: string | null;
  subject_id: string | null;
  demo: boolean;
  can_return_to_account: boolean;
};
type Session = {
  demoEnabled: boolean;
  pairing: boolean;
  setActor: (actor: Actor | null) => void;
  actor: Actor | null;
  loading: boolean;
  selectRole: (role: CompanyDemoRole) => Promise<void>;
  restoreAccount: () => Promise<void>;
  signOut: () => Promise<void>;
};
const Context = createContext<Session | null>(null);

export function SessionProvider({ children }: { children: ReactNode }) {
  const [actor, setActor] = useState<Actor | null>(null);
  const [pairing, setPairing] = useState(false);
  const [demoEnabled, setDemoEnabled] = useState(false);
  const [loading, setLoading] = useState(true);

  useEffect(() => {
    let live = true;
    request<{ demo: boolean; pairing?: boolean }>("/session/mode").then((mode) => {
      if (live) { setDemoEnabled(mode.demo); setPairing(!!mode.pairing); }
    }).catch(() => {});
    request<Actor>("/session")
      .then((session) => { if (live) setActor(session); })
      .catch(() => {})
      .finally(() => { if (live) setLoading(false); });
    return () => { live = false; };
  }, []);

  async function selectRole(role: CompanyDemoRole) {
    setActor(await request<Actor>("/session/demo/" + role, { method: "POST" }));
  }

  async function restoreAccount() {
    try {
      setActor(await request<Actor>("/session/account", { method: "POST" }));
    } catch (error) {
      await request<Actor>("/session").then(setActor).catch(() => {});
      throw error;
    }
  }

  async function signOut() {
    await requestNoContent("/session", { method: "DELETE" });
    setActor(null);
  }

  return <Context.Provider value={{ actor, loading, selectRole, restoreAccount, signOut, demoEnabled, pairing, setActor }}>{children}</Context.Provider>;
}

export function useSession(): Session {
  const session = useContext(Context);
  if (!session) throw new Error("SessionProvider is required.");
  return session;
}
