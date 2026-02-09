"use client"

import { CheckCircle2, Loader2 } from "lucide-react"

type VisualStepId = "ACCOUNT" | "WEBSITE" | "SCAN" | "READY"

const STEPS: Array<{ id: VisualStepId; label: string; description: string }> = [
  { id: "ACCOUNT", label: "Account", description: "Create your account" },
  { id: "WEBSITE", label: "Website", description: "Add your site URL" },
  { id: "SCAN", label: "Quick scan", description: "Discover SEO issues" },
  { id: "READY", label: "Dashboard", description: "Start optimizing" },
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
          const future = index > currentIndex

          return (
            <div
              key={step.id}
              className={[
                "rounded-lg border px-3 py-3 transition-all duration-300",
                completed
                  ? "border-primary/30 bg-primary/5"
                  : active
                    ? "border-primary bg-primary/5 shadow-sm"
                    : "border-border bg-background/60",
              ].join(" ")}
            >
              <div className="flex items-center gap-2 mb-1">
                {completed ? (
                  <CheckCircle2 className="h-4 w-4 shrink-0 text-primary" />
                ) : active ? (
                  <Loader2 className="h-4 w-4 shrink-0 animate-spin text-primary" />
                ) : (
                  <span className={`inline-flex h-4 w-4 shrink-0 items-center justify-center rounded-full border text-[10px] ${future ? "text-muted-foreground border-muted-foreground/40" : ""}`}>
                    {index + 1}
                  </span>
                )}
                <span className={`truncate font-medium text-sm ${future ? "text-muted-foreground" : completed ? "text-primary" : "text-foreground"}`}>
                  {step.label}
                </span>
              </div>
              <p className="text-[10px] text-muted-foreground leading-tight pl-6">
                {step.description}
              </p>
            </div>
          )
        })}
      </div>
    </div>
  )
}

export type { VisualStepId }
