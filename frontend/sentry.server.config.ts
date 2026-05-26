import * as Sentry from "@sentry/nextjs"

function readSampleRate(value: string | undefined, fallback: number): number {
  if (!value) {
    return fallback
  }

  const parsed = Number.parseFloat(value)
  if (!Number.isFinite(parsed)) {
    return fallback
  }

  return Math.min(Math.max(parsed, 0), 1)
}

function readBoolean(value: string | undefined, fallback: boolean): boolean {
  if (!value) {
    return fallback
  }

  return ["1", "true", "yes", "on"].includes(value.trim().toLowerCase())
}

Sentry.init({
  dsn: process.env.NEXT_PUBLIC_SENTRY_DSN,
  environment:
    process.env.SENTRY_ENVIRONMENT ||
    process.env.NEXT_PUBLIC_SENTRY_ENVIRONMENT ||
    process.env.NODE_ENV ||
    "development",
  release: process.env.SENTRY_RELEASE,
  sendDefaultPii: false,
  enableLogs: readBoolean(
    process.env.SENTRY_ENABLE_LOGS || process.env.NEXT_PUBLIC_SENTRY_ENABLE_LOGS,
    true,
  ),
  tracesSampleRate: readSampleRate(process.env.SENTRY_TRACES_SAMPLE_RATE, 0.05),
})
