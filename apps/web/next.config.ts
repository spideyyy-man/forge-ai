import type { NextConfig } from "next";

// Evaluated at build time, like the NEXT_PUBLIC_* values the browser bundle uses.
const apiOrigin = new URL(process.env.NEXT_PUBLIC_API_URL || "http://localhost:8000/api").origin;
const wsOrigin = new URL(process.env.NEXT_PUBLIC_WS_URL || "ws://localhost:8000/ws/user").origin;
const isDev = process.env.NODE_ENV === "development";

// No nonces: they would force dynamic rendering, so inline scripts stay allowed.
const csp = [
  "default-src 'self'",
  `script-src 'self' 'unsafe-inline'${isDev ? " 'unsafe-eval'" : ""}`,
  "style-src 'self' 'unsafe-inline'",
  "img-src 'self' blob: data:",
  "font-src 'self'",
  `connect-src 'self' ${apiOrigin} ${wsOrigin}`,
  "object-src 'none'",
  "base-uri 'self'",
  "form-action 'self'",
  "frame-ancestors 'none'",
].join("; ");

const nextConfig: NextConfig = {
  cacheComponents: true,
  partialPrefetching: true,
  // Only the Docker build needs it; `npm start` keeps working elsewhere.
  output: process.env.NEXT_OUTPUT === "standalone" ? "standalone" : undefined,
  poweredByHeader: false,
  // For pages opened through a tunnel or proxy (src/lib/backend.ts). "api" is the compose service.
  // The API's collection routes end in "/", so the slash has to survive.
  skipTrailingSlashRedirect: true,
  experimental: { proxyTimeout: 300_000 },
  async rewrites() {
    return [
      { source: "/api/:path*/", destination: "http://api:8000/api/:path*/" },
      { source: "/api/:path*", destination: "http://api:8000/api/:path*" },
      { source: "/ws/:path*", destination: "http://api:8000/ws/:path*" },
    ];
  },
  async headers() {
    return [
      {
        source: "/:path*",
        headers: [
          { key: "Content-Security-Policy", value: csp },
          { key: "X-Content-Type-Options", value: "nosniff" },
          { key: "X-Frame-Options", value: "DENY" },
          { key: "Referrer-Policy", value: "strict-origin-when-cross-origin" },
          { key: "Permissions-Policy", value: "camera=(), microphone=(), geolocation=()" },
          // Browsers ignore this over plain HTTP.
          { key: "Strict-Transport-Security", value: "max-age=31536000" },
        ],
      },
    ];
  },
};

export default nextConfig;
