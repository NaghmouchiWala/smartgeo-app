import type { RecommendationReadinessBucket } from "@/lib/action-types"

export function readinessTone(bucket?: RecommendationReadinessBucket) {
  if (bucket === "CAN_PUBLISH") return "border-emerald-200 bg-emerald-50 text-emerald-700"
  if (bucket === "NEEDS_APPROVAL") return "border-blue-200 bg-blue-50 text-blue-700"
  if (bucket === "NEEDS_SETUP") return "border-amber-200 bg-amber-50 text-amber-800"
  if (bucket === "MANUAL_WORK") return "border-slate-200 bg-slate-50 text-slate-700"
  if (bucket === "SAFETY_CHECKS") return "border-red-200 bg-red-50 text-red-700"
  return "border-border bg-background text-muted-foreground"
}

export function readinessTitle(bucket?: RecommendationReadinessBucket) {
  if (bucket === "CAN_PUBLISH") return "Ready for Publish"
  if (bucket === "NEEDS_APPROVAL") return "Needs review"
  if (bucket === "NEEDS_SETUP") return "WordPress setup"
  if (bucket === "MANUAL_WORK") return "Manual task"
  if (bucket === "SAFETY_CHECKS") return "Safety hold"
  if (bucket === "DONE") return "Done"
  return "Work queue"
}

export function proposedStatusLabelForReadiness(
  status?: string,
  bucket?: RecommendationReadinessBucket,
  label?: string | null,
) {
  if (status !== "PROPOSED") return null
  if (!bucket || bucket === "NEEDS_APPROVAL" || bucket === "ALL") return null
  return label || readinessTitle(bucket)
}
