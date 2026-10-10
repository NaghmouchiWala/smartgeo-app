"use client"

import { useState } from "react"
import Link from "next/link"
import { useRouter } from "next/navigation"

import { BrandLogo } from "@/components/brand-logo"
import { HtmlLang } from "@/components/html-lang"
import { Button } from "@/components/ui/button"
import { Card, CardContent, CardDescription, CardHeader, CardTitle } from "@/components/ui/card"
import { Input } from "@/components/ui/input"
import { Label } from "@/components/ui/label"
import { fetchJSON } from "@/lib/api-client"
import { getLocalizedPath, type MarketingLocale } from "@/lib/marketing-locale"
import { getPublicCopy } from "@/lib/public-copy"

type ForgotPasswordPageContentProps = {
  locale: MarketingLocale
}

export function ForgotPasswordPageContent({ locale }: ForgotPasswordPageContentProps) {
  const router = useRouter()
  const copy = getPublicCopy(locale).forgotPassword
  const [email, setEmail] = useState("")
  const [code, setCode] = useState("")
  const [newPassword, setNewPassword] = useState("")
  const [hasSentCode, setHasSentCode] = useState(false)
  const [error, setError] = useState("")
  const [isSending, setIsSending] = useState(false)
  const [isResetting, setIsResetting] = useState(false)
  const [success, setSuccess] = useState(false)

  const validateEmail = (value: string) => /^[^\s@]+@[^\s@]+\.[^\s@]+$/.test(value)

  const handleSendCode = async () => {
    setError("")
    if (!email.trim()) {
      setError(copy.errors.emailRequired)
      return
    }
    if (!validateEmail(email)) {
      setError(copy.errors.emailInvalid)
      return
    }

    setIsSending(true)
    const response = await fetchJSON<{ sent: boolean }>("/auth/forgot-password", undefined, {
      method: "POST",
      autoLogoutOn401: false,
      body: { email },
    })
    setIsSending(false)

    if (response.error) {
      setError(response.error || copy.errors.sendFailed)
      return
    }
    setHasSentCode(true)
  }

  const handleResetPassword = async () => {
    setError("")
    if (!code.trim()) {
      setError(copy.errors.codeRequired)
      return
    }
    if (!newPassword) {
      setError(copy.errors.passwordRequired)
      return
    }
    if (newPassword.length < 6) {
      setError(copy.errors.passwordShort)
      return
    }

    setIsResetting(true)
    const response = await fetchJSON<{ success: boolean }>("/auth/reset-password", undefined, {
      method: "POST",
      autoLogoutOn401: false,
      body: { email, code, new_password: newPassword },
    })
    setIsResetting(false)

    if (response.error || !response.data?.success) {
      setError(response.error || copy.errors.resetFailed)
      return
    }

    setSuccess(true)
    window.setTimeout(() => router.push(getLocalizedPath(locale, "/login")), 900)
  }

  return (
    <div className="min-h-screen bg-[rgb(var(--c-body))] bg-[radial-gradient(120%_80%_at_50%_-12%,rgb(var(--c-chrome)/0.07),transparent_62%)] flex items-center justify-center px-4 py-12">
      <HtmlLang lang={locale} />
      <div className="w-full max-w-md">
        <div className="flex items-center justify-center mb-10">
          <Link href={getLocalizedPath(locale, "/")} className="flex items-center gap-2 rounded-[var(--r-2)]">
            <BrandLogo iconClassName="h-12 w-[170px]" />
          </Link>
        </div>

        <Card className="rounded-[var(--r-4)] border-[var(--hair)] bg-[rgb(var(--c-card)/0.72)] py-8 shadow-[0_32px_90px_-44px_rgb(0_0_0/0.95)] backdrop-blur-[14px]">
          <CardHeader className="space-y-2 px-6 sm:px-8">
            <CardTitle className="text-2xl font-bold">{copy.title}</CardTitle>
            <CardDescription>{copy.subtitle}</CardDescription>
          </CardHeader>
          <CardContent className="space-y-5 px-6 sm:px-8">
            {error ? (
              <div className="p-3 bg-[var(--bad-bg)] text-[var(--bad)] border border-[var(--bad-line)] rounded-[var(--r-2)] text-sm">{error}</div>
            ) : null}
            {success ? (
              <div className="rounded-[var(--r-2)] border border-[var(--ok-line)] bg-[var(--ok-bg)] p-4 text-sm text-[var(--ink-1)]">
                <p className="font-semibold">{copy.sentTitle}</p>
                <p className="text-[var(--ink-3)]">{copy.backToLogin}</p>
              </div>
            ) : null}

            <div className="space-y-2">
              <Label htmlFor="reset-email" className="text-[var(--ink-2)]">{copy.email}</Label>
              <Input
                id="reset-email"
                type="email"
                placeholder="you@example.com"
                value={email}
                onChange={(event) => setEmail(event.target.value)}
                disabled={hasSentCode}
              />
            </div>

            {!hasSentCode ? (
              <>
                <Button type="button" className="btn-solid w-full h-11 rounded-full font-semibold text-base" onClick={handleSendCode} disabled={isSending}>
                  {isSending ? copy.sendLoading : copy.sendIdle}
                </Button>
                <p className="text-sm text-[var(--ink-3)] text-center">{copy.sentSubtitle}</p>
              </>
            ) : (
              <div className="space-y-4">
                <div className="rounded-[var(--r-2)] border border-[var(--hair)] bg-[rgb(var(--c-fg)/0.03)] p-3 text-sm text-[var(--ink-2)]">
                  {copy.sentTitle}. {copy.sentSubtitle}
                </div>
                <div className="space-y-2">
                  <Label htmlFor="reset-code" className="text-[var(--ink-2)]">{copy.code}</Label>
                  <Input id="reset-code" inputMode="numeric" maxLength={6} value={code} onChange={(event) => setCode(event.target.value.replace(/\D/g, "").slice(0, 6))} />
                </div>
                <div className="space-y-2">
                  <Label htmlFor="new-password" className="text-[var(--ink-2)]">{copy.newPassword}</Label>
                  <Input
                    id="new-password"
                    type="password"
                    value={newPassword}
                    onChange={(event) => setNewPassword(event.target.value)}
                  />
                </div>
                <Button type="button" className="btn-solid w-full h-11 rounded-full font-semibold text-base" onClick={handleResetPassword} disabled={isResetting}>
                  {isResetting ? copy.resetLoading : copy.resetIdle}
                </Button>
              </div>
            )}

            <div className="pt-2 text-center text-sm">
              <Link href={getLocalizedPath(locale, "/login")} className="text-[var(--chrome)] font-medium underline-offset-4 transition-colors duration-[var(--t-hover)] ease-[var(--e-out-quart)] hover:underline">
                {copy.backToLogin}
              </Link>
            </div>
          </CardContent>
        </Card>
      </div>
    </div>
  )
}
