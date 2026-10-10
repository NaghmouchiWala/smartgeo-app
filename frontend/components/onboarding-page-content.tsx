"use client"

import React from "react"
import { useState, useEffect, useRef } from "react"
import { useRouter } from "next/navigation"
import Link from "next/link"
import { Button } from "@/components/ui/button"
import { Input } from "@/components/ui/input"
import { Label } from "@/components/ui/label"
import { Card, CardContent, CardDescription, CardHeader, CardTitle } from "@/components/ui/card"
import { fetchJSON } from "@/lib/api-client"
import { getUser, setProjectId, isAuthenticated, logout, getProjectId, isEmailVerificationRequired } from "@/lib/auth"
import { ArrowRight, Globe } from "lucide-react"
import { QuickScanProgress } from "@/components/quick-scan-progress"
import { OnboardingSteps, type VisualStepId } from "@/components/onboarding-steps"
import { BrandLogo } from "@/components/brand-logo"
import { HtmlLang } from "@/components/html-lang"
import { getLocalizedPath, type MarketingLocale } from "@/lib/marketing-locale"
import { getPublicCopy } from "@/lib/public-copy"

type OnboardingStep = "PROJECT_CREATED" | "SCAN_RUNNING" | "SCAN_DONE" | "SCAN_FAILED" | "READY"

type OnboardingStatus = {
  step: OnboardingStep
  progress: number
  error?: string | null
  job_id?: string | null
  pages_scanned?: number
  actions_generated?: number
}

const sleep = (ms: number) => new Promise((resolve) => setTimeout(resolve, ms))

const toVisualStep = (isBootstrapping: boolean, scanStep: OnboardingStep): VisualStepId => {
  if (!isBootstrapping) return "WEBSITE"
  if (scanStep === "SCAN_DONE" || scanStep === "READY") return "READY"
  return "SCAN"
}

type OnboardingPageContentProps = {
  locale: MarketingLocale
}

export function OnboardingPageContent({ locale }: OnboardingPageContentProps) {
  const router = useRouter()
  const [projectName, setProjectName] = useState("")
  const [baseUrl, setBaseUrl] = useState("")
  const [isLoading, setIsLoading] = useState(false)
  const [isBootstrapping, setIsBootstrapping] = useState(false)
  const [error, setError] = useState("")
  const [user, setUser] = useState<{ name: string; email: string } | null>(null)
  const [isInitializing, setIsInitializing] = useState(true)
  const [scanStep, setScanStep] = useState<OnboardingStep>("PROJECT_CREATED")
  const [scanProgress, setScanProgress] = useState(0)
  const [scanError, setScanError] = useState<string | null>(null)
  const [pagesScanned, setPagesScanned] = useState(0)
  const [actionsGenerated, setActionsGenerated] = useState(0)
  const mountedRef = useRef(true)
  const copy = getPublicCopy(locale).onboarding

  useEffect(() => {
    mountedRef.current = true
    return () => {
      mountedRef.current = false
    }
  }, [])

  useEffect(() => {
    const isSwitchMode = typeof window !== "undefined" && new URLSearchParams(window.location.search).get("mode") === "switch"

    if (!isAuthenticated()) {
      router.push(getLocalizedPath(locale, "/login"))
      return
    }

    const currentUser = getUser()
    if (isEmailVerificationRequired() && currentUser && currentUser.email_verified === false) {
      router.push(getLocalizedPath(locale, "/verify-email"))
      return
    }

    if (!isSwitchMode && getProjectId()) {
      router.push("/dashboard")
      return
    }

    if (isSwitchMode) {
      setUser(currentUser)
      setIsInitializing(false)
      return
    }

    const checkExistingProjects = async () => {
      try {
        const response = await fetchJSON("/projects")
        if (!response.error && response.data) {
          const projects = response.data as Array<{ id: string; name: string }>
          if (projects.length > 0) {
            setProjectId(projects[0].id)
            router.push("/dashboard")
            return
          }
        }
      } catch (err) {
        console.warn("Failed to check existing projects:", err)
      }

      setUser(currentUser)
      setIsInitializing(false)
    }

    checkExistingProjects()
  }, [locale, router])

  const validateUrl = (url: string): boolean => {
    try {
      new URL(url.startsWith("http") ? url : `https://${url}`)
      return true
    } catch {
      return false
    }
  }

  const monitorQuickScan = async (projectId: string) => {
    let consecutiveErrors = 0
    let stagnantAtZeroSeconds = 0
    let lastScannedPages = 0

    for (let i = 0; i < 100; i += 1) {
      const statusRes = await fetchJSON<OnboardingStatus>(`/projects/${projectId}/onboarding-status`)
      if (!mountedRef.current) return

      if (statusRes.error || !statusRes.data) {
        consecutiveErrors += 1
        if (consecutiveErrors >= 3) {
          setScanError("Unable to refresh scan status. Please continue to dashboard and retry from Crawl.")
        }
        await sleep(3000)
        if (!mountedRef.current) return
        continue
      }

      consecutiveErrors = 0
      const data = statusRes.data
      const scannedPages = data.pages_scanned ?? 0
      const progressValue = data.progress ?? 0

      setScanStep(data.step)
      setScanProgress(progressValue)
      setScanError(data.error ?? null)
      setPagesScanned(scannedPages)
      setActionsGenerated(data.actions_generated ?? 0)

      if (data.step === "SCAN_DONE" || data.step === "READY") {
        await sleep(800)
        if (mountedRef.current) {
          router.push("/dashboard")
        }
        return
      }

      if (data.step === "SCAN_FAILED") {
        return
      }

      if (data.step === "SCAN_RUNNING" && progressValue === 0 && scannedPages <= lastScannedPages) {
        stagnantAtZeroSeconds += 3
      } else {
        stagnantAtZeroSeconds = 0
      }
      lastScannedPages = Math.max(lastScannedPages, scannedPages)

      if (stagnantAtZeroSeconds >= 90) {
        setScanStep("SCAN_FAILED")
        setScanError("Quick scan is still queued. Check backend worker, then retry from Crawl.")
        return
      }

      await sleep(3000)
      if (!mountedRef.current) return
    }

    if (mountedRef.current) {
      setScanStep("SCAN_FAILED")
      setScanError("Quick scan timeout. You can continue to dashboard and launch scan from Crawl.")
    }
  }

  const handleSubmit = async (e: React.FormEvent) => {
    e.preventDefault()
    setError("")

    if (!projectName.trim()) {
      setError(copy.errors.websiteNameRequired)
      return
    }

    if (!baseUrl.trim()) {
      setError(copy.errors.websiteUrlRequired)
      return
    }

    if (!validateUrl(baseUrl)) {
      setError(copy.errors.websiteUrlInvalid)
      return
    }

    setIsLoading(true)

    try {
      let formattedUrl = baseUrl.trim()
      if (!formattedUrl.startsWith("http://") && !formattedUrl.startsWith("https://")) {
        formattedUrl = `https://${formattedUrl}`
      }

      const response = await fetchJSON("/projects", undefined, {
        method: "POST",
        body: {
          name: projectName.trim(),
          base_url: formattedUrl,
        },
      })

      if (response.error) {
        setError(response.error)
        setIsLoading(false)
        return
      }

      const data = response.data as {
        id: string
        name: string
        base_url: string
      }

      setProjectId(data.id)
      setIsBootstrapping(true)
      setScanStep("SCAN_RUNNING")
      setScanProgress(0)
      setScanError(null)
      setPagesScanned(0)
      setActionsGenerated(0)

      const quickScanRes = await fetchJSON(`/projects/${data.id}/quick-scan`, undefined, {
        method: "POST",
      })
      if (quickScanRes.error) {
        console.warn("Quick scan warning:", quickScanRes.error)
        setIsBootstrapping(false)
        router.push("/dashboard")
        return
      }

      void monitorQuickScan(data.id)
    } catch {
      setError(copy.errors.createFailed)
      setIsLoading(false)
      setIsBootstrapping(false)
    }
  }

  if (isInitializing) {
    return (
      <div className="min-h-screen bg-[rgb(var(--c-body))] bg-[radial-gradient(120%_80%_at_50%_-12%,rgb(var(--c-chrome)/0.07),transparent_62%)] flex items-center justify-center px-4 py-12">
        <HtmlLang lang={locale} />
        <div className="text-center">
          <div className="animate-spin rounded-full h-12 w-12 border-2 border-[var(--hair-2)] border-b-[var(--chrome)] mx-auto mb-4" />
          <p className="text-[var(--ink-2)]">{copy.loading}</p>
        </div>
      </div>
    )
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

        <OnboardingSteps currentStep={toVisualStep(isBootstrapping, scanStep)} locale={locale} className="mb-4" />

        {isBootstrapping ? (
          <QuickScanProgress
            step={scanStep}
            progress={scanProgress}
            pagesScanned={pagesScanned}
            actionsGenerated={actionsGenerated}
            error={scanError}
            onContinue={() => router.push("/dashboard")}
            locale={locale}
          />
        ) : (
          <Card className="rounded-[var(--r-4)] border-[var(--hair)] bg-[rgb(var(--c-card)/0.72)] py-8 shadow-[0_32px_90px_-44px_rgb(0_0_0/0.95)] backdrop-blur-[14px]">
            <CardHeader className="space-y-2 px-6 sm:px-8">
              <div className="flex items-center gap-2 mb-2">
                <div className="w-8 h-8 bg-[rgb(var(--c-chrome)/0.08)] border border-[var(--hair-2)] rounded-[var(--r-2)] flex items-center justify-center">
                  <Globe className="w-4 h-4 text-[var(--chrome)]" />
                </div>
                <CardTitle className="text-2xl font-bold">{copy.cardTitle}</CardTitle>
              </div>
              <CardDescription>
                {user ? copy.cardSubtitleHi.replace("{name}", user.name) : copy.cardSubtitleDefault}
              </CardDescription>
            </CardHeader>

            <CardContent className="px-6 sm:px-8">
              <form onSubmit={handleSubmit} className="space-y-4">
                {error && <div className="p-3 bg-[var(--bad-bg)] text-[var(--bad)] border border-[var(--bad-line)] rounded-[var(--r-2)] text-sm">{error}</div>}

                <div className="space-y-2">
                  <Label htmlFor="projectName" className="text-sm font-medium text-[var(--ink-2)]">{copy.websiteName}</Label>
                  <Input id="projectName" type="text" placeholder="My Business" value={projectName} onChange={(e) => setProjectName(e.target.value)} required className="h-10" />
                  <p className="text-xs text-[var(--ink-3)]">{copy.websiteNameHint}</p>
                </div>

                <div className="space-y-2">
                  <Label htmlFor="baseUrl" className="text-sm font-medium text-[var(--ink-2)]">{copy.websiteUrl}</Label>
                  <Input id="baseUrl" type="text" placeholder="example.com" value={baseUrl} onChange={(e) => setBaseUrl(e.target.value)} required className="h-10" />
                  <p className="text-xs text-[var(--ink-3)]">{copy.websiteUrlHint}</p>
                </div>

                <Button type="submit" className="btn-solid w-full h-11 rounded-full font-semibold text-base" disabled={isLoading || isBootstrapping}>
                  {isLoading ? copy.submitLoading : copy.submitIdle}
                  <ArrowRight className="w-4 h-4 ml-2" />
                </Button>
              </form>

              <div className="mt-6 pt-6 border-t border-[var(--hair)] text-center text-sm">
                <div className="flex items-center justify-between">
                  {user && (
                    <span className="text-[var(--ink-3)] text-xs">
                      {copy.signedInAs} <span className="font-medium text-[var(--ink-1)]">{user.email}</span>
                    </span>
                  )}
                  <button
                    onClick={() => {
                      logout()
                      router.push(getLocalizedPath(locale, "/login"))
                    }}
                    className="text-xs text-[var(--chrome)] font-medium underline-offset-4 transition-colors duration-[var(--t-hover)] ease-[var(--e-out-quart)] hover:underline"
                  >
                    {copy.signOut}
                  </button>
                </div>
              </div>
            </CardContent>
          </Card>
        )}
      </div>
    </div>
  )
}
