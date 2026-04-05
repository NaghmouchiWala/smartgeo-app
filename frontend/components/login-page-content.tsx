"use client"

import { useCallback, useEffect, useState } from "react"
import { useRouter } from "next/navigation"
import Link from "next/link"
import { Button } from "@/components/ui/button"
import { Input } from "@/components/ui/input"
import { Label } from "@/components/ui/label"
import { Card, CardContent, CardDescription, CardHeader, CardTitle } from "@/components/ui/card"
import { fetchJSON } from "@/lib/api-client"
import { setToken, setUser, isAuthenticated, getProjectId, setProjectId } from "@/lib/auth"
import { BrandLogo } from "@/components/brand-logo"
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
        user: { id: string; name: string; email: string }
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

        <Card className="border-border/50 shadow-lg">
          <CardHeader className="space-y-2">
            <CardTitle className="text-2xl font-bold">{copy.title}</CardTitle>
            <CardDescription>{copy.subtitle}</CardDescription>
          </CardHeader>

          <CardContent>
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
                  <span className="text-xs text-muted-foreground">{copy.forgotPassword}</span>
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

            <div className="mt-6 pt-6 border-t border-border text-center text-sm">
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
