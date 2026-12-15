export async function api<T>(path: string, options?: { data?: unknown; method?: string; signal?: AbortSignal; customer?: number }): Promise<T> {
  const form = options?.data instanceof FormData;
  const headers = new Headers();
  if (options?.data !== undefined && !form) headers.set("Content-Type", "application/json");
  if (options?.customer !== undefined) headers.set("X-Helper-Customer", String(options.customer));
  const response = await fetch("/api/" + path, {
    method: options?.method ?? (options?.data === undefined ? "GET" : "POST"),
    signal: options?.signal, cache: "no-store",
    headers,
    body: form ? options?.data as FormData : options?.data === undefined ? undefined : JSON.stringify(options.data),
  });
  const data = await response.json().catch(() => ({}));
  if (!response.ok) throw new Error(data.error || "The helper could not complete this request.");
  return data as T;
}
