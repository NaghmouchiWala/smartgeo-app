"use client"

import { AlertTriangle, CheckCircle2, Radar, ArrowRight } from "lucide-react"
import { Card, CardContent, CardDescription, CardHeader, CardTitle } from "@/components/ui/card"
import { Progress } from "@/components/ui/progress"
import { Button } from "@/components/ui/button"
import { getPublicCopy } from "@/lib/public-copy"
import type { MarketingLocale } from "@/lib/marketing-locale"

type OnboardingStep =
  | "PROJECT_CREATED"
  | "SCAN_RUNNING"
  | "SCAN_DONE"
  | "SCAN_FAILED"
  | "READY"

type QuickScanProgressProps = {
  step: OnboardingStep
  progress: number
  pagesScanned: number
  actionsGenerated: number
  error?: string | null
  onContinue: () => void
  locale: MarketingLocale
}

export function QuickScanProgress({
  step,
  progress,
  pagesScanned,
  actionsGenerated,
  error,
  onContinue,
  locale,
}: QuickScanProgressProps) {
  const copy = getPublicCopy(locale).onboarding
  const stepLabels = copy.progressLabels
  const meta = stepLabels[step] ?? stepLabels.PROJECT_CREATED
  const finished = step === "SCAN_DONE" || step === "READY" || step === "SCAN_FAILED"
  const isRunning = step === "SCAN_RUNNING" || step === "PROJECT_CREATED"

  return (
    <Card className="border-hair-2 shadow-[0_24px_64px_-32px_rgb(0_0_0/0.9)]">
      <CardHeader className="space-y-2 pb-4">
        <div className="flex items-center gap-3">
          {finished && step !== "SCAN_FAILED" ? (
            <div className="h-10 w-10 rounded-full bg-[var(--ok-bg)] flex items-center justify-center">
              <CheckCircle2 className="h-5 w-5 text-[var(--ok)]" />
            </div>
          ) : step === "SCAN_FAILED" ? (
            <div className="h-10 w-10 rounded-full bg-[var(--bad-bg)] flex items-center justify-center">
              <AlertTriangle className="h-5 w-5 text-[var(--bad)]" />
            </div>
          ) : (
            <div className="h-10 w-10 rounded-full bg-[rgb(var(--c-accent)/0.1)] flex items-center justify-center">
              <Radar className="h-5 w-5 text-live animate-pulse" />
            </div>
          )}
          <div>
            <CardTitle className="text-xl font-bold">{meta.title}</CardTitle>
            <CardDescription className="text-sm">{meta.subtitle}</CardDescription>
          </div>
        </div>
      </CardHeader>

      <CardContent className="space-y-5">
        <div className="space-y-2">
          <div className="flex items-center justify-between text-sm">
            <span className="text-muted-foreground">
              {isRunning ? copy.progressUi.scanning : finished ? copy.progressUi.complete : copy.progressUi.progress}
            </span>
            <span className="font-data tabular font-semibold text-ink-1">{progress}%</span>
          </div>
          <Progress value={progress} className="h-2" />
        </div>

        <div className="grid grid-cols-2 gap-3">
          <div className="rounded-lg border border-hair bg-[var(--s-sunken)] p-4">
            <p className="text-xs text-muted-foreground mb-1">{copy.progressUi.pagesDiscovered}</p>
            <p className="font-data tabular text-2xl font-bold text-ink-1">{pagesScanned}</p>
          </div>
          <div className="rounded-lg border border-hair bg-[var(--s-sunken)] p-4">
            <p className="text-xs text-muted-foreground mb-1">{copy.progressUi.actionsGenerated}</p>
            <p className="font-data tabular text-2xl font-bold text-ink-1">{actionsGenerated}</p>
          </div>
        </div>

        {isRunning && <p className="text-xs text-muted-foreground text-center leading-relaxed">{copy.progressUi.runningHint}</p>}

        {error && <div className="rounded-lg border tone-bad p-3 text-sm">{error}</div>}

        <Button onClick={onContinue} className="w-full h-11 font-semibold text-base gap-2" variant={finished ? "default" : "outline"}>
          {finished ? copy.progressUi.openDashboard : copy.progressUi.continueToDashboard}
          <ArrowRight className="h-4 w-4" />
        </Button>
      </CardContent>
    </Card>
  )
}
