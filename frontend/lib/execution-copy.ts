const EXECUTION_STATUS_LABELS: Record<string, string> = {
  DRY_RUN_OK: "Preview ready",
  APPLIED: "Published",
  APPLY_FAILED: "Publish failed",
  SCHEDULED: "Scheduled",
  ROLLED_BACK: "Reverted",
  ROLLBACK_FAILED: "Revert failed",
  ROLLBACK_CONFLICT: "Review before reverting",
  SKIPPED_UNSUPPORTED: "Needs manual update",
  SKIPPED_NOT_APPROVED: "Approval needed",
  SKIPPED_ALREADY_CLAIMED: "Already in progress",
  SKIPPED_IDEMPOTENT: "Already up to date",
  ERROR: "Error",
}

export function formatExecutionStatus(status: string): string {
  const normalized = status.toUpperCase()
  return EXECUTION_STATUS_LABELS[normalized] || normalized.replaceAll("_", " ")
}

export function formatExecutionMessage(message?: string | null): string | null {
  if (!message) return null
  if (
    message.startsWith("Remote CMS update may have succeeded;")
    || message.startsWith("Remote apply succeeded but local update failed:")
  ) {
    return "SmartGEO could not confirm the final local state after publishing. Check the live CMS item before retrying or repairing this execution."
  }
  if (message.startsWith("Remote rollback may have succeeded;")) {
    return "SmartGEO could not confirm the final local state after reverting. Check the live CMS item before retrying or marking the rollback resolved."
  }
  if (message.startsWith("Unsupported action type:")) {
    return "This change type is not available for one-click publishing yet."
  }
  if (message === "Alt text action requires manual review or unsupported CMS media resolution") {
    return "This image update still needs manual work on the connected CMS."
  }
  if (
    message === "FAQ auto-apply requires a SmartGEO WordPress Companion installation"
    || message === "FAQ auto-apply requires SmartGEO WordPress Companion endpoints"
    || message === "SmartGEO Companion is not installed on this site"
  ) {
    return "Install SmartGEO Companion on WordPress before publishing FAQ changes from the dashboard."
  }
  if (
    message === "SmartGEO Companion is installed but not compatible with FAQ auto-apply"
    || message.startsWith("SmartGEO Companion is missing FAQ capabilities:")
  ) {
    return "Update SmartGEO Companion before publishing FAQ changes from the dashboard."
  }
  if (message === "No CMS mapping found for action page") {
    return "This page is not mapped to a CMS item yet."
  }
  if (message === "SmartGEO Companion FAQ state changed since apply") {
    return "The FAQ changed in WordPress after publishing. Review the latest version before reverting."
  }
  return message
}
