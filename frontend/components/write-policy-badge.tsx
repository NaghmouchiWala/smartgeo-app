"use client"

import { Badge } from "@/components/ui/badge"
import type { WritePolicyMode } from "@/lib/action-types"
import { AlertCircle, Plug } from "lucide-react"

export function getWritePolicyModeLabel(mode?: WritePolicyMode | null): string {
  if (mode === "auto_safe") return "WordPress target ready"
  if (mode === "companion_enhanced") return "Companion supported"
  return "Manual task"
}

export function WritePolicyBadge({ mode }: { mode?: WritePolicyMode | null }) {
  if (!mode) return null
  return (
    <Badge
      variant={mode === "manual_review" ? "secondary" : "outline"}
      className={mode === "auto_safe" ? "tone-ok" : mode === "companion_enhanced" ? "tone-info" : "tone-neutral"}
    >
      {getWritePolicyModeLabel(mode)}
    </Badge>
  )
}

export function CompanionBadge() {
  return (
    <Badge variant="secondary" className="gap-1 tone-info">
      <Plug className="h-3 w-3" />
      Companion
    </Badge>
  )
}

export function VisibleContentBadge() {
  return (
    <Badge variant="secondary" className="gap-1 tone-warn">
      <AlertCircle className="h-3 w-3" />
      Visible content
    </Badge>
  )
}

export function RecommendationConfidenceBadge({ confidence }: { confidence?: "HIGH" | "MEDIUM" | "LOW" | null }) {
  if (!confidence) return null
  const className =
    confidence === "HIGH"
      ? "tone-ok"
      : confidence === "MEDIUM"
        ? "tone-warn"
        : "tone-neutral"
  return (
    <Badge variant="secondary" className={className}>
      {confidence} confidence
    </Badge>
  )
}
