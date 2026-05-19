import { describe, it, expect } from "vitest"
import { formatExecutionStatus, formatExecutionMessage } from "@/lib/execution-copy"

describe("formatExecutionStatus", () => {
  it.each([
    ["APPLIED", "Published"],
    ["APPLY_FAILED", "Publish failed"],
    ["SCHEDULED", "Scheduled"],
    ["ROLLED_BACK", "Reverted"],
    ["ROLLBACK_FAILED", "Revert failed"],
    ["ROLLBACK_CONFLICT", "Review before reverting"],
    ["SKIPPED_UNSUPPORTED", "Needs manual update"],
    ["SKIPPED_NOT_APPROVED", "Approval needed"],
    ["SKIPPED_ALREADY_CLAIMED", "Already in progress"],
    ["SKIPPED_IDEMPOTENT", "Already up to date"],
    ["DRY_RUN_OK", "Preview ready"],
    ["ERROR", "Error"],
  ])("maps %s -> %s", (status, expected) => {
    expect(formatExecutionStatus(status)).toBe(expected)
  })

  it("falls back to uppercased + space-separated for unknown status", () => {
    expect(formatExecutionStatus("some_weird_status")).toBe("SOME WEIRD STATUS")
  })

  it("handles lowercase input by normalizing", () => {
    expect(formatExecutionStatus("applied")).toBe("Published")
  })
})

describe("formatExecutionMessage", () => {
  it("returns null for empty string", () => {
    expect(formatExecutionMessage("")).toBeNull()
  })

  it("returns null for null", () => {
    expect(formatExecutionMessage(null)).toBeNull()
  })

  it("returns null for undefined", () => {
    expect(formatExecutionMessage(undefined)).toBeNull()
  })

  it("maps unsupported action type message", () => {
    expect(formatExecutionMessage("Unsupported action type: ADD_STRUCTURED_DATA")).toBe(
      "This change type needs manual review or a safer CMS path before publishing from SmartGEO."
    )
  })

  it("maps alt text message", () => {
    expect(
      formatExecutionMessage(
        "Alt text action requires manual review or unsupported CMS media resolution"
      )
    ).toBe("This image update still needs manual work on the connected CMS.")
  })

  it("maps FAQ companion not installed message", () => {
    expect(
      formatExecutionMessage("FAQ auto-apply requires a SmartGEO WordPress Companion installation")
    ).toBe(
      "Install SmartGEO Companion on WordPress before publishing FAQ changes from the dashboard."
    )
  })

  it("maps FAQ companion incompatible message", () => {
    expect(
      formatExecutionMessage(
        "SmartGEO Companion is installed but not compatible with FAQ auto-apply"
      )
    ).toBe(
      "Update SmartGEO Companion before publishing FAQ changes from the dashboard."
    )
  })

  it("maps CMS mapping missing message", () => {
    expect(formatExecutionMessage("No CMS mapping found for action page")).toBe(
      "SmartGEO has not matched this page to a WordPress item yet."
    )
  })

  it("maps remote apply reconcile-needed message", () => {
    expect(
      formatExecutionMessage(
        "Remote apply succeeded but local update failed: Simulated read-after-write timeout"
      )
    ).toBe(
      "SmartGEO could not confirm the final local state after publishing. Check the live CMS item before retrying or repairing this execution."
    )
  })

  it("maps remote rollback reconcile-needed message", () => {
    expect(
      formatExecutionMessage(
        "Remote rollback may have succeeded; review the live CMS state before retrying or marking this execution repaired. Original error: timeout"
      )
    ).toBe(
      "SmartGEO could not confirm the final local state after reverting. Check the live CMS item before retrying or marking the rollback resolved."
    )
  })

  it("maps FAQ state changed message", () => {
    expect(
      formatExecutionMessage("SmartGEO Companion FAQ state changed since apply")
    ).toBe(
      "The FAQ changed in WordPress after publishing. Review the latest version before reverting."
    )
  })

  it("passes unknown messages through unchanged", () => {
    expect(formatExecutionMessage("Something unexpected happened")).toBe(
      "Something unexpected happened"
    )
  })
})
