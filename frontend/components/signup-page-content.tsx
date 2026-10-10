"use client"

import { useCallback, useEffect, useState } from "react"
import { useRouter } from "next/navigation"
import Link from "next/link"
import { Button } from "@/components/ui/button"
import { Input } from "@/components/ui/input"
import { Label } from "@/components/ui/label"
import { Card, CardContent, CardDescription, CardHeader, CardTitle } from "@/components/ui/card"
import { Separator } from "@/components/ui/separator"
import { fetchJSON } from "@/lib/api-client"
import { getUser, setToken, setUser, isAuthenticated } from "@/lib/auth"
import { BrandLogo } from "@/components/brand-logo"
import { GoogleSignInButton } from "@/components/google-sign-in-button"
import { Eye, EyeOff } from "lucide-react"
import { HtmlLang } from "@/components/html-lang"
import { getLocalizedPath, type MarketingLocale } from "@/lib/marketing-locale"
import { getPublicCopy } from "@/lib/public-copy"

type SignupPageContentProps = {
  locale: MarketingLocale
}

export function SignupPageContent({ locale }: SignupPageContentProps) {
  const router = useRouter()
  const [fullName, setFullName] = useState("")
  const [email, setEmail] = useState("")
  const [password, setPassword] = useState("")
  const [confirmPassword, setConfirmPassword] = useState("")
  const [isLoading, setIsLoading] = useState(false)
  const [error, setError] = useState("")
  const [success, setSuccess] = useState(false)
  const [showPassword, setShowPassword] = useState(false)
  const [showConfirmPassword, setShowConfirmPassword] = useState(false)
  const [shake, setShake] = useState(false)
  const copy = getPublicCopy(locale).signup

  useEffect(() => {
    if (isAuthenticated()) {
      router.push(getLocalizedPath(locale, "/onboarding"))
    }
  }, [locale, router])

  const validateEmail = (value: string) => /^[^\s@]+@[^\s@]+\.[^\s@]+$/.test(value)

  const getPasswordStrength = (pw: string): { score: number; label: string; color: string } => {
    if (!pw) return { score: 0, label: "", color: "" }
    let score = 0
    if (pw.length >= 6) score++
    if (pw.length >= 10) score++
    if (/[A-Z]/.test(pw)) score++
    if (/[0-9]/.test(pw)) score++
    if (/[^A-Za-z0-9]/.test(pw)) score++
    if (score <= 1) return { score: 1, label: copy.strength.weak, color: "bg-[var(--bad)]" }
    if (score <= 2) return { score: 2, label: copy.strength.fair, color: "bg-[var(--bad)]" }
    if (score <= 3) return { score: 3, label: copy.strength.good, color: "bg-[var(--warn)]" }
    if (score <= 4) return { score: 4, label: copy.strength.strong, color: "bg-[var(--ok)]" }
    return { score: 5, label: copy.strength.veryStrong, color: "bg-[var(--ok)]" }
  }

  const passwordStrength = getPasswordStrength(password)

  const handleGoogleCredential = useCallback(async (idToken: string) => {
    setError("")
    setIsLoading(true)
    const response = await fetchJSON("/auth/google", undefined, {
      method: "POST",
      autoLogoutOn401: false,
      body: { id_token: idToken },
    })

    if (response.error) {
      setError(response.error || copy.errors.googleFailed)
      setShake(true)
      setTimeout(() => setShake(false), 500)
      setIsLoading(false)
      return
    }

    const data = response.data as {
      access_token: string
      user: { id: string; name: string; email: string; email_verified: boolean; auth_provider: string }
    }

    setToken(data.access_token)
    setUser(data.user)
    router.push(getLocalizedPath(locale, "/onboarding"))
  }, [copy.errors.googleFailed, locale, router])

  const handleSubmit = async (e: React.FormEvent) => {
    e.preventDefault()
    setError("")
    setSuccess(false)

    if (!fullName.trim()) {
      setError(copy.errors.fullNameRequired)
      setShake(true)
      setTimeout(() => setShake(false), 500)
      return
    }

    if (!email.trim()) {
      setError(copy.errors.emailRequired)
      setShake(true)
      setTimeout(() => setShake(false), 500)
      return
    }

    if (!validateEmail(email)) {
      setError(copy.errors.emailInvalid)
      setShake(true)
      setTimeout(() => setShake(false), 500)
      return
    }

    if (!password) {
      setError(copy.errors.passwordRequired)
      setShake(true)
      setTimeout(() => setShake(false), 500)
      return
    }

    if (password.length < 6) {
      setError(copy.errors.passwordShort)
      setShake(true)
      setTimeout(() => setShake(false), 500)
      return
    }

    if (password !== confirmPassword) {
      setError(copy.errors.passwordMismatch)
      setShake(true)
      setTimeout(() => setShake(false), 500)
      return
    }

    setIsLoading(true)

    try {
      const response = await fetchJSON("/auth/signup", undefined, {
        method: "POST",
        autoLogoutOn401: false,
        body: {
          name: fullName,
          email,
          password,
        },
      })

      if (response.error) {
        setError(response.error)
        setShake(true)
        setTimeout(() => setShake(false), 500)
        setIsLoading(false)
        return
      }

      const data = response.data as {
        access_token: string
        user: { id: string; name: string; email: string; email_verified: boolean; auth_provider: string }
      }

      setToken(data.access_token)
      setUser(data.user)
      setSuccess(true)

      setTimeout(() => {
        router.push(getLocalizedPath(locale, "/onboarding"))
      }, 800)
    } catch {
      setError(copy.errors.createFailed)
      setShake(true)
      setTimeout(() => setShake(false), 500)
      setIsLoading(false)
    }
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
          <CardHeader className="space-y-3 px-6 pb-5 sm:px-8">
            <div className="inline-flex w-fit items-center rounded-full border border-[var(--hair-2)] bg-[rgb(var(--c-fg)/0.04)] px-3 py-1 text-[11px] font-medium uppercase tracking-[0.22em] text-[var(--ink-2)]">
              {copy.eyebrow}
            </div>
            <CardTitle className="text-2xl font-bold">{copy.title}</CardTitle>
            <CardDescription>{copy.subtitle}</CardDescription>
          </CardHeader>

          <CardContent className="space-y-6 px-6 sm:px-8">
            {success ? (
              <div className="text-center py-6 space-y-4">
                <div className="w-12 h-12 bg-[var(--ok-bg)] border border-[var(--ok-line)] rounded-full flex items-center justify-center mx-auto">
                  <svg className="w-6 h-6 text-[var(--ok)]" fill="none" stroke="currentColor" viewBox="0 0 24 24">
                    <path strokeLinecap="round" strokeLinejoin="round" strokeWidth={2} d="M5 13l4 4L19 7" />
                  </svg>
                </div>
                <div>
                  <p className="font-semibold text-[var(--ink-1)] mb-1">{copy.successTitle}</p>
                  <p className="text-sm text-[var(--ink-3)]">{copy.successSubtitle}</p>
                </div>
              </div>
            ) : (
              <div className={`space-y-5 ${shake ? "animate-shake" : ""}`}>
                <GoogleSignInButton locale={locale} mode="signup" onCredential={handleGoogleCredential} />
                <div className="flex items-center gap-3">
                  <Separator className="flex-1" />
                  <span className="text-xs uppercase tracking-[0.2em] text-[var(--ink-3)]">{copy.googleDivider}</span>
                  <Separator className="flex-1" />
                </div>
                <form onSubmit={handleSubmit} className="space-y-4">
                  {error && <div className="p-3 bg-[var(--bad-bg)] text-[var(--bad)] border border-[var(--bad-line)] rounded-[var(--r-2)] text-sm">{error}</div>}

                  <div className="space-y-2">
                    <Label htmlFor="fullName" className="text-sm font-medium text-[var(--ink-2)]">{copy.fullName}</Label>
                    <Input id="fullName" type="text" placeholder="John Doe" value={fullName} onChange={(e) => setFullName(e.target.value)} required className="h-10" />
                  </div>

                  <div className="space-y-2">
                    <Label htmlFor="email" className="text-sm font-medium text-[var(--ink-2)]">{copy.email}</Label>
                    <Input id="email" type="email" placeholder="you@example.com" value={email} onChange={(e) => setEmail(e.target.value)} required className="h-10" />
                  </div>

                  <div className="space-y-2">
                    <Label htmlFor="password" className="text-sm font-medium text-[var(--ink-2)]">{copy.password}</Label>
                    <div className="relative">
                      <Input id="password" type={showPassword ? "text" : "password"} placeholder="********" value={password} onChange={(e) => setPassword(e.target.value)} required className="h-10 pr-10" />
                      <button
                        type="button"
                        onClick={() => setShowPassword(!showPassword)}
                        className="absolute right-3 top-1/2 -translate-y-1/2 rounded-[var(--r-1)] text-[var(--ink-3)] transition-colors duration-[var(--t-hover)] ease-[var(--e-out-quart)] hover:text-[var(--ink-1)]"
                        aria-label={showPassword ? "Hide password" : "Show password"}
                      >
                        {showPassword ? <EyeOff className="h-4 w-4" /> : <Eye className="h-4 w-4" />}
                      </button>
                    </div>
                    {password && (
                      <div className="space-y-1.5">
                        <div className="flex gap-1">
                          {[1, 2, 3, 4, 5].map((i) => (
                            <div key={i} className={`h-1 flex-1 rounded-full transition-colors ${i <= passwordStrength.score ? passwordStrength.color : "bg-[rgb(var(--c-fg)/0.12)]"}`} />
                          ))}
                        </div>
                        <p className="text-xs text-[var(--ink-3)]">{passwordStrength.label}</p>
                      </div>
                    )}
                  </div>

                  <div className="space-y-2">
                    <Label htmlFor="confirmPassword" className="text-sm font-medium text-[var(--ink-2)]">{copy.confirmPassword}</Label>
                    <div className="relative">
                      <Input id="confirmPassword" type={showConfirmPassword ? "text" : "password"} placeholder="********" value={confirmPassword} onChange={(e) => setConfirmPassword(e.target.value)} required className="h-10 pr-10" />
                      <button
                        type="button"
                        onClick={() => setShowConfirmPassword(!showConfirmPassword)}
                        className="absolute right-3 top-1/2 -translate-y-1/2 rounded-[var(--r-1)] text-[var(--ink-3)] transition-colors duration-[var(--t-hover)] ease-[var(--e-out-quart)] hover:text-[var(--ink-1)]"
                        aria-label={showConfirmPassword ? "Hide password" : "Show password"}
                      >
                        {showConfirmPassword ? <EyeOff className="h-4 w-4" /> : <Eye className="h-4 w-4" />}
                      </button>
                    </div>
                  </div>

                  <Button type="submit" className="btn-solid w-full h-11 rounded-full font-semibold text-base" disabled={isLoading}>
                    {isLoading ? copy.submitLoading : copy.submitIdle}
                  </Button>
                </form>
              </div>
            )}

            <div className="border-t border-[var(--hair)] pt-6 text-center text-sm">
              <span className="text-[var(--ink-3)]">{copy.haveAccount} </span>
              <Link href={getLocalizedPath(locale, "/login")} className="text-[var(--chrome)] font-medium underline-offset-4 transition-colors duration-[var(--t-hover)] ease-[var(--e-out-quart)] hover:underline">
                {copy.signIn}
              </Link>
            </div>
          </CardContent>
        </Card>
      </div>
    </div>
  )
}
