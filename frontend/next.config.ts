import type { NextConfig } from "next";

const nextConfig: NextConfig = {
  output: "standalone",
  // The app is fully request-time (auth cookies, streaming proxy), so Cache Components
  // stays off and route handlers opt out of caching with `dynamic = "force-dynamic"`.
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
