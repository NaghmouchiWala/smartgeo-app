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
    <div className="min-h-screen bg-linear-to-br from-primary/5 via-background to-accent/5 flex items-center justify-center px-4 py-12">
      <HtmlLang lang={locale} />
      <div className="w-full max-w-md">
        <div className="flex items-center justify-center mb-8">
          <Link href={getLocalizedPath(locale, "/")} className="flex items-center gap-2">
            <BrandLogo iconClassName="h-12 w-[170px]" />
          </Link>
        </div>

        <Card className="overflow-hidden border-white/70 bg-background/95 shadow-[0_24px_80px_-32px_rgba(15,23,42,0.4)] backdrop-blur">
          <CardHeader className="space-y-3 pb-4">
            <div className="inline-flex w-fit items-center rounded-full border border-primary/15 bg-primary/5 px-3 py-1 text-[11px] font-medium uppercase tracking-[0.22em] text-primary/80">
              {copy.eyebrow}
            </div>
            <CardTitle className="text-2xl font-bold">{copy.title}</CardTitle>
            <CardDescription>{copy.subtitle}</CardDescription>
          </CardHeader>

          <CardContent className="space-y-6">
            <GoogleSignInButton locale={locale} mode="signin" onCredential={handleGoogleCredential} />
            <div className="flex items-center gap-3">
              <Separator className="flex-1" />
              <span className="text-xs uppercase tracking-[0.2em] text-muted-foreground">{copy.googleDivider}</span>
              <Separator className="flex-1" />
            </div>
            <form onSubmit={handleSubmit} className={`space-y-6 ${shake ? "animate-shake" : ""}`}>
              {error ? (
                <div className="p-3 bg-destructive/10 text-destructive border border-destructive/20 rounded-lg text-sm">{error}</div>
              ) : null}

              <div className="space-y-2">
                <Label htmlFor="email" className="text-sm font-medium">{copy.email}</Label>
                <Input id="email" type="email" placeholder="you@example.com" value={email} onChange={(e) => setEmail(e.target.value)} required className="h-10" />
              </div>

              <div className="space-y-2">
                <div className="flex items-center justify-between">
                  <Label htmlFor="password" className="text-sm font-medium">{copy.password}</Label>
                  <Link href={getLocalizedPath(locale, "/forgot-password")} className="text-xs text-muted-foreground hover:text-foreground transition-colors">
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
                    className="absolute right-3 top-1/2 -translate-y-1/2 text-muted-foreground hover:text-foreground transition-colors"
                    aria-label={showPassword ? "Hide password" : "Show password"}
                  >
                    {showPassword ? <EyeOff className="h-4 w-4" /> : <Eye className="h-4 w-4" />}
                  </button>
                </div>
              </div>

              <Button type="submit" className="w-full h-11 font-semibold text-base" disabled={isLoading}>
                {isLoading ? copy.submitLoading : copy.submitIdle}
              </Button>
            </form>

            <div className="border-t border-border pt-6 text-center text-sm">
              <span className="text-muted-foreground">{copy.noAccount} </span>
              <Link href={getLocalizedPath(locale, "/signup")} className="text-primary hover:text-primary/80 font-medium transition-colors">
                {copy.createOne}
              </Link>
            </div>
          </CardContent>
        </Card>
      </div>
    </div>
  )
}
