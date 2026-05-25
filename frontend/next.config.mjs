import { withSentryConfig } from "@sentry/nextjs"

/** @type {import('next').NextConfig} */
const nextConfig = {
  allowedDevOrigins: ["http://127.0.0.1:3000", "http://localhost:3000"],
  experimental: {
    clientTraceMetadata: ["sentry-trace", "baggage"],
  },
  // TypeScript build errors are now checked properly
  images: {
    // Enable image optimization for production (disable for dev if needed)
    unoptimized: process.env.NODE_ENV === 'development',
  },
}

export default withSentryConfig(nextConfig, {
  org: process.env.SENTRY_ORG || "wassim-fj",
  project: process.env.SENTRY_FRONTEND_PROJECT || "javascript-nextjs",
  silent: !process.env.CI,
  telemetry: false,
  sourcemaps: {
    disable: process.env.SENTRY_UPLOAD_SOURCE_MAPS !== "1",
  },
  release: {
    create: process.env.SENTRY_UPLOAD_SOURCE_MAPS === "1",
  },
  bundleSizeOptimizations: {
    excludeDebugStatements: true,
    excludeReplayIframe: true,
    excludeReplayShadowDom: true,
  },
})
