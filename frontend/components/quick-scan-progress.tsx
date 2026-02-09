"use client"

import { AlertTriangle, CheckCircle2, Radar, ArrowRight } from "lucide-react"
import { Card, CardContent, CardDescription, CardHeader, CardTitle } from "@/components/ui/card"
import { Progress } from "@/components/ui/progress"
import { Button } from "@/components/ui/button"

type OnboardingStep =
  | "PROJECT_CREATED"
  | "SCAN_RUNNING"
  | "SCAN_DONE"
  | "SCAN_FAILED"
  | "READY"

const STEP_LABELS: Record<OnboardingStep, { title: string; subtitle: string }> = {
  PROJECT_CREATED: {
    title: "Setting things up",
    subtitle: "We're preparing your first quick scan...",
  },
  SCAN_RUNNING: {
    title: "Scanning your site",
    subtitle: "We're discovering pages, analyzing SEO signals, and generating recommendations.",
  },
  SCAN_DONE: {
    title: "Scan complete!",
    subtitle: "Your first SEO recommendations are ready to review.",
  },
  READY: {
    title: "You're all set",
    subtitle: "Your dashboard is ready. Start reviewing your SEO recommendations.",
  },
  SCAN_FAILED: {
    title: "Scan needs attention",
    subtitle: "Something went wrong, but you can continue to the dashboard and retry.",
  },
}

export function QuickScanProgress({
  step,
  progress,
  pagesScanned,
  actionsGenerated,
  error,
  onContinue,
}: {
  step: OnboardingStep
  progress: number
  pagesScanned: number
  actionsGenerated: number
  error?: string | null
  onContinue: () => void
}) {
  const meta = STEP_LABELS[step] ?? STEP_LABELS.PROJECT_CREATED
  const finished = step === "SCAN_DONE" || step === "READY" || step === "SCAN_FAILED"
  const isRunning = step === "SCAN_RUNNING" || step === "PROJECT_CREATED"

  return (
    <Card className="border-border/50 shadow-lg">
      <CardHeader className="space-y-2 pb-4">
        <div className="flex items-center gap-3">
          {finished && step !== "SCAN_FAILED" ? (
            <div className="h-10 w-10 rounded-full bg-green-500/10 flex items-center justify-center">
              <CheckCircle2 className="h-5 w-5 text-green-600" />
            </div>
          ) : step === "SCAN_FAILED" ? (
            <div className="h-10 w-10 rounded-full bg-destructive/10 flex items-center justify-center">
              <AlertTriangle className="h-5 w-5 text-destructive" />
            </div>
          ) : (
            <div className="h-10 w-10 rounded-full bg-primary/10 flex items-center justify-center">
              <Radar className="h-5 w-5 text-primary animate-pulse" />
            </div>
          )}
          <div>
            <CardTitle className="text-xl font-bold">{meta.title}</CardTitle>
            <CardDescription className="text-sm">{meta.subtitle}</CardDescription>
          </div>
        </div>
      </CardHeader>

      <CardContent className="space-y-5">
        {/* Progress bar */}
        <div className="space-y-2">
          <div className="flex items-center justify-between text-sm">
            <span className="text-muted-foreground">
              {isRunning ? "Scanning..." : finished ? "Complete" : "Progress"}
            </span>
            <span className="font-semibold">{progress}%</span>
          </div>
          <Progress value={progress} className="h-2" />
        </div>

        {/* Stats */}
        <div className="grid grid-cols-2 gap-3">
          <div className="rounded-lg border border-border p-4">
            <p className="text-xs text-muted-foreground mb-1">Pages discovered</p>
            <p className="text-2xl font-bold">{pagesScanned}</p>
          </div>
          <div className="rounded-lg border border-border p-4">
            <p className="text-xs text-muted-foreground mb-1">Actions generated</p>
            <p className="text-2xl font-bold">{actionsGenerated}</p>
          </div>
        </div>

        {/* Contextual message */}
        {isRunning && (
          <p className="text-xs text-muted-foreground text-center leading-relaxed">
            This usually takes 1-2 minutes. You can wait here or continue to the dashboard.
          </p>
        )}

        {error && (
          <div className="rounded-lg border border-destructive/20 bg-destructive/5 p-3 text-sm text-destructive">
            {error}
          </div>
        )}

        {/* CTA */}
        <Button
          onClick={onContinue}
          className="w-full h-11 font-semibold text-base gap-2"
          variant={finished ? "default" : "outline"}
        >
          {finished ? "Open Dashboard" : "Continue to Dashboard"}
          <ArrowRight className="h-4 w-4" />
        </Button>
      </CardContent>
    </Card>
  )
}
