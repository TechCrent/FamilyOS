import type { NextConfig } from "next";

// The console reaches the server through its own address, so its session cookie is first-party and
// strictly same-site. Where the server
// lives is set at deployment.
const API_TARGET = process.env.API_PROXY_TARGET || "http://localhost:8000";

const nextConfig: NextConfig = {
  // R6: a self-contained server for the production image (apps/console/Dockerfile). No effect in development.
  output: "standalone",
  // The development badge would sit on the FamilyAI button; errors still show without it.
  devIndicators: false,
  // The API's paths end in "/"; don't redirect them away from it.
  skipTrailingSlashRedirect: true,
  async rewrites() {
    return [
      // The download link people send each other, when it is made with this address.
      { source: "/get/:token", destination: `${API_TARGET}/get/:token` },
      // FamilyAI alone, from the family app. The page's own address ends in "/", like the API's.
      { source: "/get/:token/familyai/page", destination: `${API_TARGET}/get/:token/familyai/page/` },
      { source: "/get/:token/familyai/page/", destination: `${API_TARGET}/get/:token/familyai/page/` },
      // Two rules, so a path ending in "/" keeps it (Django expects it).
      { source: "/api/v1/:path*/", destination: `${API_TARGET}/api/v1/:path*/` },
      { source: "/api/v1/:path*", destination: `${API_TARGET}/api/v1/:path*` },
    ];
  },
};

export default nextConfig;
