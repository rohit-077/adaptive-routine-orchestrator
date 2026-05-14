import type { NextConfig } from "next";

// Rewrites `/api/v1/*` to the FastAPI backend so the browser stays same-origin.
// Local dev → http://localhost:8000. Prod → API_PROXY_TARGET set in Vercel.
const target = process.env.API_PROXY_TARGET ?? "http://localhost:8000";

const config: NextConfig = {
  async rewrites() {
    return [
      { source: "/api/v1/:path*", destination: `${target}/api/v1/:path*` },
    ];
  },
};

export default config;
