import type { NextConfig } from "next";

const nextConfig: NextConfig = {
  output: "standalone",
  async rewrites() {
    const upstream = process.env.NEXT_API_ORIGIN ?? "http://127.0.0.1:8000";
    return [{ source: "/api/v1/:path*", destination: upstream + "/api/v1/:path*" }];
  },
};

export default nextConfig;
