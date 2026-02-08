"use client"

import { CheckCircle2, Loader2 } from "lucide-react"

type VisualStepId = "ACCOUNT" | "WEBSITE" | "SCAN" | "READY"

const STEPS: Array<{ id: VisualStepId; label: string }> = [
  { id: "ACCOUNT", label: "Account" },
  { id: "WEBSITE", label: "Website" },
  { id: "SCAN", label: "Quick scan" },
  { id: "READY", label: "Dashboard" },
]

const STEP_ORDER: Record<VisualStepId, number> = {
  ACCOUNT: 0,
  WEBSITE: 1,
  SCAN: 2,
  READY: 3,
}

export function OnboardingSteps({
  currentStep,
  className,
}: {
  currentStep: VisualStepId
  className?: string
}) {
  const currentIndex = STEP_ORDER[currentStep]

  return (
    <div className={className}>
      <div className="grid grid-cols-2 gap-2 sm:grid-cols-4 sm:gap-3">
        {STEPS.map((step, index) => {
          const completed = index < currentIndex
          const active = index === currentIndex

          return (
            <div
              key={step.id}
              className={[
                "rounded-lg border px-3 py-2 text-xs sm:text-sm",
                completed
                  ? "border-primary/30 bg-primary/10 text-primary"
                  : active
                    ? "border-primary bg-background text-foreground"
                    : "border-border bg-background/60 text-muted-foreground",
              ].join(" ")}
            >
              <div className="flex items-center gap-2">
                {completed ? (
                  <CheckCircle2 className="h-4 w-4 shrink-0" />
                ) : active ? (
                  <Loader2 className="h-4 w-4 shrink-0 animate-spin" />
                ) : (
                  <span className="inline-flex h-4 w-4 shrink-0 items-center justify-center rounded-full border text-[10px]">
                    {index + 1}
                  </span>
                )}
                <span className="truncate font-medium">{step.label}</span>
              </div>
            </div>
          )
        })}
      </div>
    </div>
  )
}

export type { VisualStepId }
