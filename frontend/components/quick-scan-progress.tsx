"use client"

import { AlertTriangle, CheckCircle2 } from "lucide-react"
import { Card, CardContent, CardDescription, CardHeader, CardTitle } from "@/components/ui/card"
import { Progress } from "@/components/ui/progress"
import { Button } from "@/components/ui/button"
import { AppEmptyState } from "@/components/empty-state"

type OnboardingStep =
  | "PROJECT_CREATED"
  | "SCAN_RUNNING"
  | "SCAN_DONE"
  | "SCAN_FAILED"
  | "READY"

const STEP_LABELS: Record<OnboardingStep, { title: string; subtitle: string }> = {
  PROJECT_CREATED: {
    title: "Project created",
    subtitle: "Preparing your first quick scan...",
  },
  SCAN_RUNNING: {
    title: "Quick scan running",
    subtitle: "Discovering pages, extracting SEO signals and generating actions.",
  },
  SCAN_DONE: {
    title: "Quick scan completed",
    subtitle: "Your first recommendations are ready.",
  },
  READY: {
    title: "Setup completed",
    subtitle: "Your dashboard is ready.",
  },
  SCAN_FAILED: {
    title: "Quick scan failed",
    subtitle: "You can continue to dashboard and retry from Crawl.",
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
  return (
    <Card className="border-border/50 shadow-lg">
      <CardHeader className="space-y-2">
        <CardTitle className="text-2xl font-bold">{meta.title}</CardTitle>
        <CardDescription>{meta.subtitle}</CardDescription>
      </CardHeader>
      <CardContent className="space-y-5">
        <div className="space-y-2">
          <div className="flex items-center justify-between text-sm">
            <span className="text-muted-foreground">Progress</span>
            <span className="font-medium">{progress}%</span>
          </div>
          <Progress value={progress} />
        </div>

        <div className="grid grid-cols-2 gap-3 text-sm">
          <div className="rounded-md border border-border p-3">
            <p className="text-muted-foreground">Pages scanned</p>
            <p className="text-xl font-semibold">{pagesScanned}</p>
          </div>
          <div className="rounded-md border border-border p-3">
            <p className="text-muted-foreground">Actions generated</p>
            <p className="text-xl font-semibold">{actionsGenerated}</p>
          </div>
        </div>

        {error ? (
          <div className="rounded-md border border-destructive/20 bg-destructive/10 p-3 text-sm text-destructive">
            {error}
          </div>
        ) : step === "SCAN_DONE" || step === "READY" ? (
          <AppEmptyState
            icon={CheckCircle2}
            title="Quick scan finished"
            description="Your first SEO opportunities are ready in the dashboard."
            actionLabel="Open dashboard"
            onAction={onContinue}
          />
        ) : null}

        {step === "SCAN_FAILED" ? (
          <AppEmptyState
            icon={AlertTriangle}
            title="Scan needs your attention"
            description="You can continue to the dashboard and relaunch a scan from the Crawl tab."
            actionLabel="Continue in dashboard"
            onAction={onContinue}
            actionVariant="outline"
          />
        ) : null}

        <Button onClick={onContinue} className="w-full h-11 font-semibold text-base" variant={finished ? "default" : "outline"}>
          {finished ? "Go to dashboard" : "Continue in dashboard"}
        </Button>
      </CardContent>
    </Card>
  )
}
