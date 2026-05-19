"use client"

import { Badge } from "@/components/ui/badge"
import type { WritePolicyMode } from "@/lib/action-types"
import { AlertCircle, Plug } from "lucide-react"

export function getWritePolicyModeLabel(mode?: WritePolicyMode | null): string {
  if (mode === "auto_safe") return "Safe publishing path"
  if (mode === "companion_enhanced") return "Companion supported"
  return "Manual review"
}

export function WritePolicyBadge({ mode }: { mode?: WritePolicyMode | null }) {
  if (!mode) return null
  return <Badge variant={mode === "manual_review" ? "secondary" : "outline"}>{getWritePolicyModeLabel(mode)}</Badge>
}

export function CompanionBadge() {
  return (
    <Badge variant="secondary" className="gap-1 border-blue-200 bg-blue-50 text-blue-600 dark:bg-blue-950/30 dark:text-blue-300">
      <Plug className="h-3 w-3" />
      Companion
    </Badge>
  )
}

export function VisibleContentBadge() {
  return (
    <Badge variant="secondary" className="gap-1 border-amber-200 bg-amber-50 text-amber-700 dark:bg-amber-950/30 dark:text-amber-300">
      <AlertCircle className="h-3 w-3" />
      Visible content
    </Badge>
  )
}

export function RecommendationConfidenceBadge({ confidence }: { confidence?: "HIGH" | "MEDIUM" | "LOW" | null }) {
  if (!confidence) return null
  const className =
    confidence === "HIGH"
      ? "border-emerald-200 bg-emerald-50 text-emerald-700 dark:bg-emerald-950/30 dark:text-emerald-300"
      : confidence === "MEDIUM"
        ? "border-amber-200 bg-amber-50 text-amber-700 dark:bg-amber-950/30 dark:text-amber-300"
        : "border-slate-200 bg-slate-50 text-slate-700 dark:bg-slate-900/40 dark:text-slate-300"
  return (
    <Badge variant="secondary" className={className}>
      {confidence} confidence
    </Badge>
  )
}
