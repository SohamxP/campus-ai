import type { NextConfig } from "next";

const isPreview = process.env.VERCEL_ENV === "preview";
const backend = process.env.NEXT_PUBLIC_AI_API_URL?.replace(/\/$/, "");

const nextConfig: NextConfig = {
  env: { NEXT_PUBLIC_CAMPUS_PREVIEW: String(isPreview) },
  async rewrites() {
    // Preview domains are not in FastAPI's production CORS allowlist. Forward
    // only the existing study API namespaces to the configured fixed origin.
    if (!isPreview || !backend || !/^https:\/\//.test(backend)) return [];
    return [
      { source: "/preview-api/courses", destination: backend + "/courses" },
      ...["courses", "documents", "query", "quiz"].map(prefix => ({
        source: "/preview-api/" + prefix + "/:path*",
        destination: backend + "/" + prefix + "/:path*",
      })),
    ];
  },
};
export default nextConfig;
