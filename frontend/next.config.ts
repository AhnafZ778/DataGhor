import type { NextConfig } from "next";

const hosted = process.env.VERCEL === "1" || process.env.DATAGHOR_VERCEL_BUILD === "1";

function apiOrigin() {
  const value = process.env.NEXT_API_ORIGIN?.trim();
  if (!hosted) return value || "http://127.0.0.1:8000";
  const invalid = new Error("Set NEXT_API_ORIGIN to the public HTTPS API origin, e.g. https://api.example.com (no path or credentials).");
  if (!value || !/^https:\/\/[a-z0-9.-]+(:[0-9]+)?\/?$/i.test(value)) throw invalid;
  let url: URL;
  try {
    url = new URL(value);
  } catch {
    throw invalid;
  }
  if (!url.hostname.includes(".") || /(^|\.)(localhost|local|internal)\.?$|^[0-9.]+$/.test(url.hostname)) throw invalid;
  return url.origin;
}

const upstream = apiOrigin();
const shop = process.env.NEXT_PUBLIC_HELPER_ORIGIN;
if (hosted && (shop || process.env.CLASSROOM_PASSWORD) &&
    (!shop || !/^https:\/\/[a-z0-9.-]+\.[a-z]{2,63}$/i.test(shop) ||
     !/^[a-f0-9]{48}$/.test(process.env.CLASSROOM_PASSWORD || ""))) {
  throw new Error("Set NEXT_PUBLIC_HELPER_ORIGIN and CLASSROOM_PASSWORD together for the paired sites.");
}
const nextConfig: NextConfig = {
  env: { NEXT_PUBLIC_CLASSROOM: hosted && shop ? "1" : "0" },
  ...(hosted ? {} : { output: "standalone" }),
  async rewrites() {
    return [{ source: "/api/v1/:path*", destination: upstream + "/api/v1/:path*" }];
  },
  async headers() {
    return [{ source: "/api/v1/:path*", headers: [{ key: "Cache-Control", value: "private, no-store" }] }];
  },
};

export default nextConfig;
