"use client"

import { useEffect, useMemo, useRef, useState } from "react"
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
import { getProjectId, getUser, isAuthenticated, logout, setUser } from "@/lib/auth"
import { isEmailVerificationRequired } from "@/lib/auth"

type VerifyEmailPageContentProps = {
  locale: MarketingLocale
}

const CODE_LENGTH = 6

export function VerifyEmailPageContent({ locale }: VerifyEmailPageContentProps) {
  const router = useRouter()
  const copy = getPublicCopy(locale).verifyEmail
  const [digits, setDigits] = useState<string[]>(Array.from({ length: CODE_LENGTH }, () => ""))
  const [error, setError] = useState("")
  const [isSubmitting, setIsSubmitting] = useState(false)
  const [isResending, setIsResending] = useState(false)
  const [success, setSuccess] = useState(false)
  const [cooldown, setCooldown] = useState(60)
  const inputRefs = useRef<Array<HTMLInputElement | null>>([])
  const user = useMemo(() => getUser(), [])

  useEffect(() => {
    if (!isAuthenticated() || !user) {
      router.push(getLocalizedPath(locale, "/login"))
      return
    }
    if (!isEmailVerificationRequired()) {
      router.push(getProjectId() ? "/dashboard" : getLocalizedPath(locale, "/onboarding"))
      return
    }
    if (user.email_verified) {
      router.push(getProjectId() ? "/dashboard" : getLocalizedPath(locale, "/onboarding"))
    }
  }, [locale, router, user])

  useEffect(() => {
    if (cooldown <= 0) return
    const timer = window.setTimeout(() => setCooldown((value) => value - 1), 1000)
    return () => window.clearTimeout(timer)
  }, [cooldown])

  const code = digits.join("")

  const finishVerification = () => {
    const currentUser = getUser()
    if (currentUser) {
      setUser({ ...currentUser, email_verified: true })
    }
    setSuccess(true)
    window.setTimeout(() => {
      router.push(getProjectId() ? "/dashboard" : getLocalizedPath(locale, "/onboarding"))
    }, 700)
  }

  const submitCode = async (rawCode: string) => {
    if (rawCode.length !== CODE_LENGTH) {
      return
    }
    setIsSubmitting(true)
    setError("")
    const response = await fetchJSON<{ verified: boolean }>("/auth/verify-email", undefined, {
      method: "POST",
      autoLogoutOn401: false,
      body: { code: rawCode },
    })
    setIsSubmitting(false)

    if (response.error || !response.data?.verified) {
      setError(response.error || copy.errors.verifyFailed)
      return
    }
    finishVerification()
  }

  useEffect(() => {
    if (code.length === CODE_LENGTH && digits.every(Boolean) && !isSubmitting && !success) {
      void submitCode(code)
    }
  }, [code, digits, isSubmitting, success])

  const handleDigitChange = (index: number, value: string) => {
    const normalized = value.replace(/\D/g, "").slice(-1)
    const next = [...digits]
    next[index] = normalized
    setDigits(next)
    setError("")
    if (normalized && index < CODE_LENGTH - 1) {
      inputRefs.current[index + 1]?.focus()
    }
  }

  const handleKeyDown = (index: number, event: React.KeyboardEvent<HTMLInputElement>) => {
    if (event.key === "Backspace" && !digits[index] && index > 0) {
      inputRefs.current[index - 1]?.focus()
    }
  }

  const handlePaste = (event: React.ClipboardEvent<HTMLDivElement>) => {
    const pasted = event.clipboardData.getData("text").replace(/\D/g, "").slice(0, CODE_LENGTH)
    if (!pasted) {
      return
    }
    event.preventDefault()
    const next = Array.from({ length: CODE_LENGTH }, (_, index) => pasted[index] ?? "")
    setDigits(next)
    inputRefs.current[Math.min(pasted.length, CODE_LENGTH) - 1]?.focus()
  }

  const handleResend = async () => {
    if (cooldown > 0) {
      return
    }
    setIsResending(true)
    setError("")
    const response = await fetchJSON<{ sent: boolean }>("/auth/resend-verification", undefined, {
      method: "POST",
      autoLogoutOn401: false,
    })
    setIsResending(false)
    if (response.error || !response.data?.sent) {
      setError(response.error || copy.errors.resendFailed)
      return
    }
    setCooldown(60)
  }

  const handleUseDifferentEmail = () => {
    logout()
    router.push(getLocalizedPath(locale, "/signup"))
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
          <CardContent className="space-y-6 px-6 sm:px-8">
            {error ? (
              <div className="p-3 bg-[var(--bad-bg)] text-[var(--bad)] border border-[var(--bad-line)] rounded-[var(--r-2)] text-sm">{error}</div>
            ) : null}
            {success ? (
              <div className="rounded-[var(--r-2)] border border-[var(--ok-line)] bg-[var(--ok-bg)] p-4 text-sm text-[var(--ink-1)]">
                <p className="font-semibold">{copy.successTitle}</p>
                <p className="text-[var(--ink-3)]">{copy.successSubtitle}</p>
              </div>
            ) : null}

            <div className="space-y-2">
              <Label className="text-[var(--ink-2)]">{copy.codeLabel}</Label>
              <div className="flex gap-2" onPaste={handlePaste}>
                {digits.map((digit, index) => (
                  <Input
                    key={index}
                    ref={(node) => {
                      inputRefs.current[index] = node
                    }}
                    inputMode="numeric"
                    maxLength={1}
                    value={digit}
                    onChange={(event) => handleDigitChange(index, event.target.value)}
                    onKeyDown={(event) => handleKeyDown(index, event)}
                    className="h-12 text-center text-lg font-semibold font-data tabular"
                  />
                ))}
              </div>
            </div>

            <Button
              type="button"
              className="btn-solid w-full h-11 rounded-full font-semibold text-base"
              onClick={() => {
                if (code.length !== CODE_LENGTH) {
                  setError(copy.errors.missingCode)
                  return
                }
                void submitCode(code)
              }}
              disabled={isSubmitting || success}
            >
              {isSubmitting ? copy.submitLoading : copy.submitIdle}
            </Button>

            <div className="space-y-3 text-center">
              <Button type="button" variant="ghost" onClick={handleResend} disabled={isResending || cooldown > 0} className="text-[var(--ink-2)] hover:text-[var(--ink-1)]">
                {isResending ? copy.resendLoading : copy.resendIdle}
              </Button>
              <p className="text-xs text-[var(--ink-3)]">
                {cooldown > 0 ? copy.resendCooldown.replace("{seconds}", String(cooldown)) : "\u00a0"}
              </p>
              <Button type="button" variant="link" onClick={handleUseDifferentEmail} className="h-auto p-0 text-[var(--chrome)]">
                {copy.changeEmail}
              </Button>
            </div>
          </CardContent>
        </Card>
      </div>
    </div>
  )
}
