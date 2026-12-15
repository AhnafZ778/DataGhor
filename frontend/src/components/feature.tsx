"use client";

import { useCallback, useEffect, useState, type ReactNode } from "react";

import { request } from "./api";

export type Result<T> = {
  data: T | undefined;
  error: string;
  loading: boolean;
  reload: () => void;
};

export function useRead<T>(path: string, active: boolean, scope?: string, pollMs?: number): Result<T> {
  const [data, setData] = useState<T>();
  const [error, setError] = useState("");
  const [loading, setLoading] = useState(active);
  const [revision, setRevision] = useState(0);
  const reload = useCallback(() => setRevision((value) => value + 1), []);

  useEffect(() => {
    if (!active) return;
    let current = true;
    request<T>(path)
      .then((response) => {
        if (current) {
          setData(response);
          setError("");
        }
      })
      .catch((err: Error) => { if (current) setError(err.message); })
      .finally(() => { if (current) setLoading(false); });
    return () => { current = false; };
  }, [path, active, revision, scope]);

  useEffect(() => {
    if (!active || !pollMs) return;
    const timer = setInterval(reload, pollMs);
    return () => clearInterval(timer);
  }, [active, pollMs, reload]);

  return { data, error, loading, reload };
}

export function useAction(after?: () => void) {
  const [busy, setBusy] = useState(false);
  const [message, setMessage] = useState("");
  const [error, setError] = useState("");
  async function run(task: () => Promise<unknown>, success = "") {
    setBusy(true);
    setError("");
    setMessage("");
    try {
      await task();
      setMessage(success);
      after?.();
    } catch (err) {
      setError(err instanceof Error ? err.message : "Could not complete the request.");
    } finally {
      setBusy(false);
    }
  }
  return { busy, error, message, run };
}

export function Feedback({ error, message, loading }: { error?: string; message?: string; loading?: boolean }) {
  return <>
    {loading && <p role="status">Loading…</p>}
    {error && <p role="alert" className="alert error">{error}</p>}
    {message && <p role="status" className="alert">{message}</p>}
  </>;
}

export function Panel({ title, children }: { title: string; children: ReactNode }) {
  return <section className="feature-panel"><h2>{title}</h2>{children}</section>;
}

export function Field({ label, children }: { label: string; children: ReactNode }) {
  return <label className="data-field"><span>{label}</span>{children}</label>;
}

export function Empty({ children }: { children: ReactNode }) {
  return <p className="empty-state">{children}</p>;
}

const purposes: ReadonlyArray<[value: string, label: string]> = [
  ["identity_check", "Identity check"],
  ["home_delivery", "Home delivery"],
  ["promo_sms", "Promotional SMS"],
];

export function PurposeOptions() {
  return <>{purposes.map(([value, label]) => <option key={value} value={value}>{label}</option>)}</>;
}

export function dhakaTime(value: string) {
  return new Intl.DateTimeFormat("en-GB", {
    dateStyle: "medium", timeStyle: "short", timeZone: "Asia/Dhaka",
  }).format(new Date(value));
}
