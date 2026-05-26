import { NextResponse } from "next/server"
import * as Sentry from "@sentry/nextjs"
import nodemailer from "nodemailer"
import { z } from "zod"

const requestSchema = z.object({
  firstName: z.string().min(1).max(100),
  lastName: z.string().min(1).max(100),
  workEmail: z.string().email(),
  companyName: z.string().min(1).max(200),
  website: z.string().url(),
  companySize: z.string().max(50).optional().or(z.literal("")),
  phone: z.string().max(50).optional().or(z.literal("")),
  useCase: z.string().max(2000).optional().or(z.literal("")),
  lead_type: z.enum(["sales", "demo"]),
  source: z.enum(["pricing_contact_sales", "hero_demo"]),
  faxNumber: z.string().max(200).optional().or(z.literal("")),
})

const CONTACT_RATE_LIMIT_WINDOW_MS = 60 * 60 * 1000
const CONTACT_RATE_LIMIT_MAX = 8
const CONTACT_MAX_BODY_BYTES = 16 * 1024
const contactRateLimit = new Map<string, { count: number; resetAt: number }>()

export const runtime = "nodejs"

function escapeHtml(value: string) {
  return value
    .replaceAll("&", "&amp;")
    .replaceAll("<", "&lt;")
    .replaceAll(">", "&gt;")
    .replaceAll('"', "&quot;")
    .replaceAll("'", "&#39;")
}

function buildEmailHtml(payload: z.infer<typeof requestSchema>) {
  const fullName = escapeHtml(`${payload.firstName} ${payload.lastName}`)
  const email = escapeHtml(payload.workEmail)
  const company = escapeHtml(payload.companyName)
  const website = escapeHtml(payload.website)
  const companySize = escapeHtml(payload.companySize || "-")
  const phone = escapeHtml(payload.phone || "-")
  const requestType = escapeHtml(formatLeadType(payload.lead_type))
  const source = escapeHtml(formatSource(payload.source))
  const useCase = escapeHtml(payload.useCase || "-")

  return `
  <div style="font-family: Arial, sans-serif; line-height: 1.5; color: #111827;">
    <h2 style="margin-bottom: 12px;">New ${requestType} request</h2>
    <table style="border-collapse: collapse; width: 100%;">
      <tr><td style="padding: 6px 0; font-weight: 600;">Request type</td><td>${requestType}</td></tr>
      <tr><td style="padding: 6px 0; font-weight: 600;">Name</td><td>${fullName}</td></tr>
      <tr><td style="padding: 6px 0; font-weight: 600;">Email</td><td>${email}</td></tr>
      <tr><td style="padding: 6px 0; font-weight: 600;">Company</td><td>${company}</td></tr>
      <tr><td style="padding: 6px 0; font-weight: 600;">Website</td><td>${website}</td></tr>
      <tr><td style="padding: 6px 0; font-weight: 600;">Company size</td><td>${companySize}</td></tr>
      <tr><td style="padding: 6px 0; font-weight: 600;">Phone</td><td>${phone}</td></tr>
      <tr><td style="padding: 6px 0; font-weight: 600;">Submitted from</td><td>${source}</td></tr>
    </table>
    <hr style="margin: 16px 0; border: none; border-top: 1px solid #e5e7eb;" />
    <p style="font-weight: 600; margin-bottom: 6px;">Use case / goals</p>
    <p style="white-space: pre-wrap;">${useCase}</p>
  </div>`
}

function formatLeadType(value: string) {
  if (value === "sales") return "sales"
  if (value === "demo") return "demo"
  return value.replaceAll("_", " ")
}

function formatSource(value: string) {
  const labels: Record<string, string> = {
    hero_demo: "Website - Request a Demo",
    pricing_contact_sales: "Pricing page - Contact Sales",
  }

  return labels[value] || value.replaceAll("_", " ")
}

function buildEmailText(payload: z.infer<typeof requestSchema>) {
  const requestType = formatLeadType(payload.lead_type)

  return [
    `New ${requestType} request`,
    "",
    `Request type: ${requestType}`,
    `Name: ${payload.firstName} ${payload.lastName}`,
    `Email: ${payload.workEmail}`,
    `Company: ${payload.companyName}`,
    `Website: ${payload.website}`,
    `Company size: ${payload.companySize || "-"}`,
    `Phone: ${payload.phone || "-"}`,
    `Submitted from: ${formatSource(payload.source)}`,
    "",
    "Use case / goals:",
    payload.useCase || "-",
  ].join("\n")
}

function getClientIp(req: Request) {
  if ((process.env.CONTACT_TRUST_PROXY_HEADERS || "false").toLowerCase() !== "true") {
    return "proxy-untrusted"
  }

  const headers = req.headers
  const forwardedFor = headers.get("x-forwarded-for")?.split(",")[0]?.trim()
  const realIp = headers.get("x-real-ip")?.trim()
  const cfIp = headers.get("cf-connecting-ip")?.trim()

  return forwardedFor || realIp || cfIp || "unknown"
}

function rateLimitKey(value: string) {
  return value.trim().toLowerCase() || "unknown"
}

function safeWebsiteHost(value: string) {
  try {
    return new URL(value).host.toLowerCase()
  } catch {
    return "invalid"
  }
}

function isRateLimited(key: string) {
  const now = Date.now()

  for (const [key, value] of contactRateLimit.entries()) {
    if (value.resetAt <= now) {
      contactRateLimit.delete(key)
    }
  }

  const normalizedKey = rateLimitKey(key)
  const current = contactRateLimit.get(normalizedKey)

  if (!current) {
    contactRateLimit.set(normalizedKey, {
      count: 1,
      resetAt: now + CONTACT_RATE_LIMIT_WINDOW_MS,
    })
    return false
  }

  if (current.count >= CONTACT_RATE_LIMIT_MAX) {
    return true
  }

  current.count += 1
  return false
}

type EmailMessage = {
  from: string
  to: string
  replyTo: string
  subject: string
  html: string
  text: string
}

function getSmtpConfig() {
  const host = process.env.SMTP_HOST
  const user = process.env.SMTP_USER
  const pass = process.env.SMTP_PASSWORD

  if (!host || !user || !pass) {
    return null
  }

  const port = Number.parseInt(process.env.SMTP_PORT || "465", 10)
  const secure = (process.env.SMTP_SECURE || "true").toLowerCase() !== "false"

  return {
    host,
    port: Number.isFinite(port) ? port : 465,
    secure,
    auth: { user, pass },
  }
}

async function sendWithSmtp(message: EmailMessage) {
  const smtpConfig = getSmtpConfig()

  if (!smtpConfig) {
    return false
  }

  const transporter = nodemailer.createTransport(smtpConfig)

  await transporter.sendMail({
    from: message.from,
    to: message.to,
    replyTo: message.replyTo,
    subject: message.subject,
    html: message.html,
    text: message.text,
  })

  return true
}

export async function POST(req: Request) {
  const startedAt = Date.now()

  try {
    const contentLength = Number.parseInt(req.headers.get("content-length") || "0", 10)
    if (Number.isFinite(contentLength) && contentLength > CONTACT_MAX_BODY_BYTES) {
      return NextResponse.json(
        { error: "Contact form payload is too large." },
        { status: 413 },
      )
    }

    const smtpUser = process.env.SMTP_USER
    const toEmail = process.env.CONTACT_TO_EMAIL || smtpUser
    const fromEmail = process.env.CONTACT_FROM_EMAIL || smtpUser

    if (!toEmail || !fromEmail) {
      return NextResponse.json(
        { error: "Contact email is not configured." },
        { status: 500 },
      )
    }

    const json = await req.json()
    const payload = requestSchema.parse(json)

    if (payload.faxNumber?.trim()) {
      Sentry.logger.info("Contact request ignored by honeypot", {
        source: payload.source,
        lead_type: payload.lead_type,
      })
      return NextResponse.json({ ok: true }, { status: 200 })
    }

    const clientIp = getClientIp(req)
    if (
      (clientIp !== "proxy-untrusted" && isRateLimited(`ip:${clientIp}`)) ||
      isRateLimited(`email:${payload.workEmail}`)
    ) {
      Sentry.logger.warn("Contact request rate limited", {
        source: payload.source,
        lead_type: payload.lead_type,
        website_host: safeWebsiteHost(payload.website),
        duration_ms: Date.now() - startedAt,
      })
      return NextResponse.json(
        { error: "Too many contact requests. Please try again later." },
        { status: 429 },
      )
    }

    const subject = `[SmartGEO] ${payload.lead_type.toUpperCase()} - ${payload.companyName}`
    const message = {
      from: fromEmail,
      to: toEmail,
      replyTo: payload.workEmail,
      subject,
      html: buildEmailHtml(payload),
      text: buildEmailText(payload),
    }

    const sentWithSmtp = await sendWithSmtp(message)
    if (!sentWithSmtp) {
      Sentry.logger.error("Contact request email not configured", {
        source: payload.source,
        lead_type: payload.lead_type,
        website_host: safeWebsiteHost(payload.website),
        duration_ms: Date.now() - startedAt,
      })
      return NextResponse.json(
        { error: "Contact email is not configured." },
        { status: 500 },
      )
    }

    Sentry.logger.info("Contact request delivered", {
      source: payload.source,
      lead_type: payload.lead_type,
      website_host: safeWebsiteHost(payload.website),
      company_size_present: Boolean(payload.companySize),
      phone_present: Boolean(payload.phone),
      use_case_present: Boolean(payload.useCase),
      duration_ms: Date.now() - startedAt,
    })

    return NextResponse.json({ ok: true }, { status: 200 })
  } catch (error) {
    if (error instanceof z.ZodError) {
      Sentry.logger.warn("Contact request validation failed", {
        issue_count: error.issues.length,
        duration_ms: Date.now() - startedAt,
      })
      return NextResponse.json(
        { error: "Invalid contact form payload." },
        { status: 400 },
      )
    }

    Sentry.captureException(error)
    Sentry.logger.error("Contact request delivery failed", {
      error_name: error instanceof Error ? error.name : "unknown",
      duration_ms: Date.now() - startedAt,
    })

    return NextResponse.json(
      { error: "Unable to send your request right now. Please try again." },
      { status: 502 },
    )
  }
}
