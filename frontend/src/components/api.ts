async function send(path: string, options?: RequestInit): Promise<Response> {
  const response = await fetch("/api/v1" + path, {
    ...options,
    cache: "no-store",
    headers: options?.body && !(options.body instanceof FormData) ? { "Content-Type": "application/json", ...options.headers } : options?.headers,
  });
  if (!response.ok) {
    const body = await response.json().catch(() => null);
    throw new Error(typeof body?.detail === "string" ? body.detail : "The request could not be completed.");
  }
  return response;
}

export async function request<T>(path: string, options?: RequestInit): Promise<T> {
  const response = await send(path, options);
  return response.json();
}

export async function requestNoContent(path: string, options?: RequestInit): Promise<void> {
  await send(path, options);
}
