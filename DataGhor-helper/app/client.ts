export class ApiError extends Error {
  constructor(public status: number, message: string) { super(message); }
}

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
  // An aborted body can reject after a successful response header.
  const data = await response.json().catch(() => {
    options?.signal?.throwIfAborted();
    throw new Error("The store response was interrupted. Please try again.");
  });
  options?.signal?.throwIfAborted();
  if (!response.ok) throw new ApiError(response.status, data.error || "The helper could not complete this request.");
  return data as T;
}
