import type { NextConfig } from "next";
import { API } from "./app/api";

const nextConfig: NextConfig = {
  /* config options here */
  cacheComponents: true,
  partialPrefetching: true,
  // The browser only talks to this site, so the guest cookie belongs to one address
  rewrites: async () => [{ source: "/backend/:path*", destination: `${API}/:path*` }],
  redirects: async () => [{ source: "/demo", destination: "/demo/family", permanent: false }],
  turbopack: {
    rules: {
      "*.css": {
        loaders: ["@tailwindcss/turbopack"],
        as: "*.css",
      },
    },
  },
};

export default nextConfig;
