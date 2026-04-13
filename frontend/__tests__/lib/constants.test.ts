import { describe, it, expect } from "vitest"
import { formatActionType, ACTION_TYPE_LABELS } from "@/lib/constants"

describe("formatActionType", () => {
  it("returns the known label for UPDATE_TITLE", () => {
    expect(formatActionType("UPDATE_TITLE")).toBe("Improve page title")
  })

  it("returns the known label for UPDATE_META_DESCRIPTION", () => {
    expect(formatActionType("UPDATE_META_DESCRIPTION")).toBe("Improve meta description")
  })

  it("returns the known label for ADD_FAQ_SCHEMA", () => {
    expect(formatActionType("ADD_FAQ_SCHEMA")).toBe("Add FAQ schema")
  })

  it("falls back to human-readable format for unknown types", () => {
    expect(formatActionType("CUSTOM_ACTION_TYPE")).toBe("Custom action type")
  })

  it("capitalizes the first letter of fallback", () => {
    expect(formatActionType("my_test")).toBe("My test")
  })

  it("handles single-word unknown type", () => {
    expect(formatActionType("OPTIMIZE")).toBe("Optimize")
  })

  it("every ACTION_TYPE_LABELS key returns its mapped value", () => {
    for (const [key, expected] of Object.entries(ACTION_TYPE_LABELS)) {
      expect(formatActionType(key)).toBe(expected)
    }
  })
})
