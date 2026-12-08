"use client";

import { createContext, useContext, useEffect, useState, type ReactNode } from "react";

import { request } from "./api";

export const roles = {
  compliance_officer: "Compliance officer",
  customer: "Customer",
  company_developer: "Company developer",
  partner_vendor: "Partner vendor",
  system_admin: "System administrator",
};
export type Role = keyof typeof roles;
export type Actor = { actor_id: string; role: Role; company_id: string | null; subject_id: string | null; demo: boolean };
type Session = { demoEnabled: boolean; setActor: (actor: Actor | null) => void; actor: Actor | null; loading: boolean; selectRole: (role: Role) => Promise<void>; signOut: () => Promise<void> };
const Context = createContext<Session | null>(null);

export function SessionProvider({ children }: { children: ReactNode }) {
  const [actor, setActor] = useState<Actor | null>(null);
  const [demoEnabled, setDemoEnabled] = useState(false);
  const [loading, setLoading] = useState(true);

  useEffect(() => {
    let live = true;
    request<{ demo: boolean }>("/session/mode").then((mode) => { if (live) setDemoEnabled(mode.demo); }).catch(() => {});
    request<Actor>("/session")
      .then((session) => { if (live) setActor(session); })
      .catch(() => {})
      .finally(() => { if (live) setLoading(false); });
    return () => { live = false; };
  }, []);

  async function selectRole(role: Role) {
    setActor(await request<Actor>("/session/demo/" + role, { method: "POST" }));
  }

  async function signOut() {
    await request("/session", { method: "DELETE" });
    setActor(null);
  }

  return <Context.Provider value={{ actor, loading, selectRole, signOut, demoEnabled, setActor }}>{children}</Context.Provider>;
}

export function useSession(): Session {
  const session = useContext(Context);
  if (!session) throw new Error("SessionProvider is required.");
  return session;
}
