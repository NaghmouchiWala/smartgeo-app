"use client"

import { CheckCircle2, Loader2 } from "lucide-react"
import { getPublicCopy } from "@/lib/public-copy"
import type { MarketingLocale } from "@/lib/marketing-locale"

type VisualStepId = "ACCOUNT" | "WEBSITE" | "SCAN" | "READY"

const STEP_ORDER: Record<VisualStepId, number> = {
  ACCOUNT: 0,
  WEBSITE: 1,
  SCAN: 2,
  READY: 3,
}

export function OnboardingSteps({
  currentStep,
  locale,
  className,
}: {
  currentStep: VisualStepId
  locale: MarketingLocale
  className?: string
}) {
  const currentIndex = STEP_ORDER[currentStep]
  const copy = getPublicCopy(locale).onboarding.steps
  const steps: Array<{ id: VisualStepId; label: string; description: string }> = [
    { id: "ACCOUNT", label: copy.account.label, description: copy.account.description },
    { id: "WEBSITE", label: copy.website.label, description: copy.website.description },
    { id: "SCAN", label: copy.scan.label, description: copy.scan.description },
    { id: "READY", label: copy.ready.label, description: copy.ready.description },
  ]

  return (
    <div className={className}>
      <div className="grid grid-cols-2 gap-2 sm:grid-cols-4 sm:gap-3">
        {steps.map((step, index) => {
          const completed = index < currentIndex
          const active = index === currentIndex
          const future = index > currentIndex

          return (
            <div
              key={step.id}
              className={[
                "rounded-lg border px-3 py-3 transition-all duration-300",
                completed
                  ? "border-hair-2 bg-[rgb(var(--c-fg)/0.05)]"
                  : active
                    ? "border-chrome bg-[rgb(var(--c-fg)/0.08)] shadow-sm"
                    : "border-hair bg-[rgb(var(--c-fg)/0.02)]",
              ].join(" ")}
            >
              <div className="flex items-center gap-2 mb-1">
                {completed ? (
                  <CheckCircle2 className="h-4 w-4 shrink-0 rounded-full bg-chrome p-0.5 text-[var(--chrome-ink)]" />
                ) : active ? (
                  <Loader2 className="h-4 w-4 shrink-0 animate-spin text-chrome" />
                ) : (
                  <span className={`inline-flex h-4 w-4 shrink-0 items-center justify-center rounded-full border text-[10px] ${future ? "text-ink-4 border-hair-2" : ""}`}>
                    {index + 1}
                  </span>
                )}
                <span className={`truncate font-medium text-sm ${future ? "text-ink-3" : completed ? "text-ink-2" : "text-ink-1"}`}>
                  {step.label}
                </span>
              </div>
              <p className="text-[10px] text-ink-3 leading-tight pl-6">{step.description}</p>
            </div>
          )
        })}
      </div>
    </div>
  )
}

export type { VisualStepId }
