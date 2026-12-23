import type { NextConfig } from "next";

const hosted = process.env.VERCEL === "1" || process.env.DATAGHOR_VERCEL_BUILD === "1";
const origin = process.env.NEXT_API_ORIGIN?.trim().replace(/\/$/, "");
if (hosted && (!origin || !/^https:\/\/[a-z0-9.-]+\.[a-z]{2,63}$/i.test(origin)
    || !/^[a-f0-9]{48}$/.test(process.env.CLASSROOM_PASSWORD || ""))) {
  throw new Error("Set NEXT_API_ORIGIN and CLASSROOM_PASSWORD from the paired deployment setup.");
}

const config: NextConfig = {
  ...(hosted ? {} : { output: "standalone" }),
  env: { NEXT_PUBLIC_CLASSROOM: hosted ? "1" : "0" },
  serverExternalPackages: ["pg"],
  devIndicators: false,
  async rewrites() {
    // Keep database access and the continuous sync loop together on the Docker host.
    return { beforeFiles: hosted ? [
      { source: "/api/:path*", destination: origin + "/padma/api/:path*" },
    ] : [], afterFiles: [], fallback: [] };
  },
};
export default config;
