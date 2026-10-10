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
import { setToken, setUser, isAuthenticated, getProjectId, setProjectId, getUser, isEmailVerificationRequired } from "@/lib/auth"
import { BrandLogo } from "@/components/brand-logo"
import { GoogleSignInButton } from "@/components/google-sign-in-button"
import { Eye, EyeOff } from "lucide-react"
import { HtmlLang } from "@/components/html-lang"
import { getLocalizedPath, type MarketingLocale } from "@/lib/marketing-locale"
import { getPublicCopy } from "@/lib/public-copy"

type LoginPageContentProps = {
  locale: MarketingLocale
}

export function LoginPageContent({ locale }: LoginPageContentProps) {
  const router = useRouter()
  const [email, setEmail] = useState("")
  const [password, setPassword] = useState("")
  const [isLoading, setIsLoading] = useState(false)
  const [error, setError] = useState("")
  const [showPassword, setShowPassword] = useState(false)
  const [shake, setShake] = useState(false)
  const copy = getPublicCopy(locale).login

  const redirectAfterAuth = useCallback(async () => {
    const currentUser = getUser()
    if (isEmailVerificationRequired() && currentUser && currentUser.email_verified === false) {
      router.push(getLocalizedPath(locale, "/verify-email"))
      return
    }

    const existingProjectId = getProjectId()
    const projectsResponse = await fetchJSON<Array<{ id: string }>>("/projects")
    const projects = projectsResponse.data ?? []
    if (existingProjectId && projects.some((project) => project.id === existingProjectId)) {
      router.push("/dashboard")
      return
    }
    if (projects.length === 1 && projects[0]?.id) {
      setProjectId(projects[0].id)
      router.push("/dashboard")
      return
    }

    router.push(getLocalizedPath(locale, "/onboarding"))
  }, [locale, router])

  useEffect(() => {
    if (isAuthenticated()) {
      void redirectAfterAuth()
    }
  }, [redirectAfterAuth])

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
    await redirectAfterAuth()
  }, [copy.errors.googleFailed, redirectAfterAuth])

  const handleSubmit = async (e: React.FormEvent) => {
    e.preventDefault()
    setError("")

    if (!email || !password) {
      setError(copy.errors.missingCredentials)
      setShake(true)
      setTimeout(() => setShake(false), 500)
      return
    }

    setIsLoading(true)

    try {
      const response = await fetchJSON("/auth/login", undefined, {
        method: "POST",
        autoLogoutOn401: false,
        body: {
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

      await redirectAfterAuth()
    } catch {
      setError(copy.errors.loginFailed)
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
            <GoogleSignInButton locale={locale} mode="signin" onCredential={handleGoogleCredential} />
            <div className="flex items-center gap-3">
              <Separator className="flex-1" />
              <span className="text-xs uppercase tracking-[0.2em] text-[var(--ink-3)]">{copy.googleDivider}</span>
              <Separator className="flex-1" />
            </div>
            <form onSubmit={handleSubmit} className={`space-y-6 ${shake ? "animate-shake" : ""}`}>
              {error ? (
                <div className="p-3 bg-[var(--bad-bg)] text-[var(--bad)] border border-[var(--bad-line)] rounded-[var(--r-2)] text-sm">{error}</div>
              ) : null}

              <div className="space-y-2">
                <Label htmlFor="email" className="text-sm font-medium text-[var(--ink-2)]">{copy.email}</Label>
                <Input id="email" type="email" placeholder="you@example.com" value={email} onChange={(e) => setEmail(e.target.value)} required className="h-10" />
              </div>

              <div className="space-y-2">
                <div className="flex items-center justify-between">
                  <Label htmlFor="password" className="text-sm font-medium text-[var(--ink-2)]">{copy.password}</Label>
                  <Link href={getLocalizedPath(locale, "/forgot-password")} className="text-xs text-[var(--ink-2)] underline-offset-4 transition-colors duration-[var(--t-hover)] ease-[var(--e-out-quart)] hover:text-[var(--chrome)] hover:underline">
                    {copy.forgotPassword}
                  </Link>
                </div>
                <div className="relative">
                  <Input
                    id="password"
                    type={showPassword ? "text" : "password"}
                    placeholder="********"
                    value={password}
                    onChange={(e) => setPassword(e.target.value)}
                    required
                    className="h-10 pr-10"
                  />
                  <button
                    type="button"
                    onClick={() => setShowPassword(!showPassword)}
                    className="absolute right-3 top-1/2 -translate-y-1/2 rounded-[var(--r-1)] text-[var(--ink-3)] transition-colors duration-[var(--t-hover)] ease-[var(--e-out-quart)] hover:text-[var(--ink-1)]"
                    aria-label={showPassword ? "Hide password" : "Show password"}
                  >
                    {showPassword ? <EyeOff className="h-4 w-4" /> : <Eye className="h-4 w-4" />}
                  </button>
                </div>
              </div>

              <Button type="submit" className="btn-solid w-full h-11 rounded-full font-semibold text-base" disabled={isLoading}>
                {isLoading ? copy.submitLoading : copy.submitIdle}
              </Button>
            </form>

            <div className="border-t border-[var(--hair)] pt-6 text-center text-sm">
              <span className="text-[var(--ink-3)]">{copy.noAccount} </span>
              <Link href={getLocalizedPath(locale, "/signup")} className="text-[var(--chrome)] font-medium underline-offset-4 transition-colors duration-[var(--t-hover)] ease-[var(--e-out-quart)] hover:underline">
                {copy.createOne}
              </Link>
            </div>
          </CardContent>
        </Card>
      </div>
    </div>
  )
}
