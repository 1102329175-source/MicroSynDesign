import type { NextConfig } from "next";

const backend = process.env.MICRO_API_ORIGIN || "http://127.0.0.1:8020";

const config: NextConfig = {
  devIndicators: false,
  agentRules: false,
  distDir: process.env.MICRO_NEXT_DIST_DIR || ".next",
  async rewrites() {
    return [{ source: "/api/:path*", destination: backend + "/api/:path*" }];
  },
};

export default config;
