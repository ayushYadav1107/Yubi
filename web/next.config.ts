import type { NextConfig } from "next";

// The browser only ever talks to this origin; Next proxies API calls to the
// Python service. No CORS round trips, and in Docker the API stays private.
const API_URL = process.env.BONDENGINE_API_URL ?? "http://127.0.0.1:8000";

const nextConfig: NextConfig = {
  cacheComponents: true,
  partialPrefetching: true,
  output: "standalone",
  poweredByHeader: false,
  experimental: {
    // Rewrites proxy with a 30 s default; a cold 200k-instrument benchmark takes longer.
    proxyTimeout: 180_000,
  },
  turbopack: {
    rules: {
      "*.css": {
        loaders: ["@tailwindcss/turbopack"],
        as: "*.css",
      },
    },
  },
  async rewrites() {
    return [
      { source: "/api/v1/:path*", destination: `${API_URL}/api/v1/:path*` },
      { source: "/api/ready", destination: `${API_URL}/ready` },
      // Swagger UI and the schema it loads, served from the dashboard origin
      { source: "/docs", destination: `${API_URL}/docs` },
      { source: "/openapi.json", destination: `${API_URL}/openapi.json` },
    ];
  },
};

export default nextConfig;
