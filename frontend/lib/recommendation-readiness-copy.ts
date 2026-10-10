import type { RecommendationReadinessBucket } from "@/lib/action-types"

export function readinessTone(bucket?: RecommendationReadinessBucket) {
  if (bucket === "CAN_PUBLISH") return "tone-ok"
  if (bucket === "NEEDS_APPROVAL") return "tone-info"
  if (bucket === "NEEDS_SETUP") return "tone-warn"
  if (bucket === "MANUAL_WORK") return "tone-neutral"
  if (bucket === "SAFETY_CHECKS") return "tone-bad"
  return "tone-neutral"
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
