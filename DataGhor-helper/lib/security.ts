import { createCipheriv, createDecipheriv, createHmac, randomBytes, timingSafeEqual } from "node:crypto";

export const previewCookie = process.env.DATAGHOR_PAIRING_SECRET ? "padma_present_customer" : "padma_helper_customer";
export const previewSeconds = 3600;

function secret() {
  const value = process.env.HELPER_SECRET ?? "";
  if (!/^[a-f\d]{64}$/i.test(value)) throw new Error("The helper session secret is missing.");
  return Buffer.from(value, "hex");
}

export function digest(scope: string, value: string) {
  return createHmac("sha256", secret()).update(scope + "\0" + value).digest("base64url");
}

export function previewToken(id: number) {
  const payload = id + "." + (Math.floor(Date.now() / 1000) + previewSeconds);
  return payload + "." + digest("preview-session", payload);
}

export function previewCustomer(token?: string) {
  if (!token) return null;
  const parts = token.split(".");
  if (parts.length !== 3) return null;
  const [id, expires, signature] = parts;
  const expected = Buffer.from(digest("preview-session", id + "." + expires));
  const provided = Buffer.from(signature);
  if (expected.length !== provided.length || !timingSafeEqual(expected, provided)) return null;
  if (!/^\d+$/.test(id) || !/^\d+$/.test(expires) || Number(expires) <= Date.now() / 1000) return null;
  return Number(id);
}

export function sealSession(id: number, value: string) {
  const key = createHmac("sha256", secret()).update("upstream-cookie-v1").digest();
  const iv = randomBytes(12);
  const cipher = createCipheriv("aes-256-gcm", key, iv);
  cipher.setAAD(Buffer.from(String(id)));
  return Buffer.concat([iv, cipher.update(value, "utf8"), cipher.final(), cipher.getAuthTag()]).toString("base64url");
}

export function openSession(id: number, value: string) {
  const bytes = Buffer.from(value, "base64url");
  const key = createHmac("sha256", secret()).update("upstream-cookie-v1").digest();
  const cipher = createDecipheriv("aes-256-gcm", key, bytes.subarray(0, 12));
  cipher.setAAD(Buffer.from(String(id)));
  cipher.setAuthTag(bytes.subarray(-16));
  return Buffer.concat([cipher.update(bytes.subarray(12, -16)), cipher.final()]).toString("utf8");
}

export function permittedOrigin(request: Request) {
  const port = process.env.HELPER_PORT || "3001";
  const origin = request.headers.get("origin");
  if (process.env.HELPER_PUBLIC_ORIGIN) return origin === process.env.HELPER_PUBLIC_ORIGIN;
  return origin === "http://localhost:" + port || origin === "http://127.0.0.1:" + port;
}
