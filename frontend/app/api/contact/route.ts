import { NextResponse } from "next/server"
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
  lead_type: z.string().max(50),
  source: z.string().max(100),
})

const RESEND_API_URL = "https://api.resend.com/emails"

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
  const source = escapeHtml(payload.source)
  const useCase = escapeHtml(payload.useCase || "-")

  return `
  <div style="font-family: Arial, sans-serif; line-height: 1.5; color: #111827;">
    <h2 style="margin-bottom: 12px;">New ${payload.lead_type} request</h2>
    <table style="border-collapse: collapse; width: 100%;">
      <tr><td style="padding: 6px 0; font-weight: 600;">Name</td><td>${fullName}</td></tr>
      <tr><td style="padding: 6px 0; font-weight: 600;">Email</td><td>${email}</td></tr>
      <tr><td style="padding: 6px 0; font-weight: 600;">Company</td><td>${company}</td></tr>
      <tr><td style="padding: 6px 0; font-weight: 600;">Website</td><td>${website}</td></tr>
      <tr><td style="padding: 6px 0; font-weight: 600;">Company size</td><td>${companySize}</td></tr>
      <tr><td style="padding: 6px 0; font-weight: 600;">Phone</td><td>${phone}</td></tr>
      <tr><td style="padding: 6px 0; font-weight: 600;">Source</td><td>${source}</td></tr>
    </table>
    <hr style="margin: 16px 0; border: none; border-top: 1px solid #e5e7eb;" />
    <p style="font-weight: 600; margin-bottom: 6px;">Use case / goals</p>
    <p style="white-space: pre-wrap;">${useCase}</p>
  </div>`
}

function buildEmailText(payload: z.infer<typeof requestSchema>) {
  return [
    `New ${payload.lead_type} request`,
    "",
    `Name: ${payload.firstName} ${payload.lastName}`,
    `Email: ${payload.workEmail}`,
    `Company: ${payload.companyName}`,
    `Website: ${payload.website}`,
    `Company size: ${payload.companySize || "-"}`,
    `Phone: ${payload.phone || "-"}`,
    `Source: ${payload.source}`,
    "",
    "Use case / goals:",
    payload.useCase || "-",
  ].join("\n")
}

export async function POST(req: Request) {
  try {
    const resendApiKey = process.env.RESEND_API_KEY
    const toEmail = process.env.CONTACT_TO_EMAIL
    const fromEmail = process.env.CONTACT_FROM_EMAIL || "onboarding@resend.dev"

    if (!resendApiKey || !toEmail) {
      return NextResponse.json(
        { error: "Contact email is not configured." },
        { status: 500 },
      )
    }

    const json = await req.json()
    const payload = requestSchema.parse(json)
    const subject = `[1Click SEO] ${payload.lead_type.toUpperCase()} - ${payload.companyName}`

    const resendResponse = await fetch(RESEND_API_URL, {
      method: "POST",
      headers: {
        Authorization: `Bearer ${resendApiKey}`,
        "Content-Type": "application/json",
      },
      body: JSON.stringify({
        from: fromEmail,
        to: [toEmail],
        reply_to: payload.workEmail,
        subject,
        html: buildEmailHtml(payload),
        text: buildEmailText(payload),
      }),
    })

    if (!resendResponse.ok) {
      const errorBody = await resendResponse.text()
      return NextResponse.json(
        { error: `Email provider error: ${errorBody}` },
        { status: 502 },
      )
    }

    return NextResponse.json({ ok: true }, { status: 200 })
  } catch (error) {
    if (error instanceof z.ZodError) {
      return NextResponse.json(
        { error: "Invalid contact form payload." },
        { status: 400 },
      )
    }

    return NextResponse.json(
      { error: "Unexpected server error." },
      { status: 500 },
    )
  }
}
