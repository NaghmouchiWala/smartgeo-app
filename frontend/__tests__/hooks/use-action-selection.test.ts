import { renderHook, act } from "@testing-library/react"
import { describe, expect, it } from "vitest"
import {
  syncActionSelection,
  toggleActionSelection,
  toggleAllSelection,
  useActionSelection,
  type ActionSelectionState,
} from "@/hooks/use-action-selection"

function selectionState(selectedIds: string[] = [], knownIds: string[] = selectedIds): ActionSelectionState {
  return {
    selectedIds: new Set(selectedIds),
    knownIds: new Set(knownIds),
  }
}

describe("syncActionSelection", () => {
  it("selects all actions on first load", () => {
    const result = syncActionSelection(selectionState(), ["a1", "a2", "a3"])
    expect(result.selectedIds).toEqual(new Set(["a1", "a2", "a3"]))
    expect(result.knownIds).toEqual(new Set(["a1", "a2", "a3"]))
  })

  it("returns empty for empty deployable list", () => {
    const result = syncActionSelection(selectionState(), [])
    expect(result.selectedIds.size).toBe(0)
    expect(result.knownIds.size).toBe(0)
  })

  it("preserves manual deselection when actions are unchanged", () => {
    const result = syncActionSelection(selectionState(["a1", "a3"], ["a1", "a2", "a3"]), ["a1", "a2", "a3"])
    expect(result.selectedIds).toEqual(new Set(["a1", "a3"]))
  })

  it("auto-selects newly arrived actions only once", () => {
    const result = syncActionSelection(selectionState(["a1"], ["a1", "a2"]), ["a1", "a2", "a3"])
    expect(result.selectedIds).toEqual(new Set(["a1", "a3"]))
    expect(result.knownIds).toEqual(new Set(["a1", "a2", "a3"]))
  })

  it("prunes stale IDs when actions are removed", () => {
    const result = syncActionSelection(selectionState(["a1", "a2", "a3"]), ["a1", "a3"])
    expect(result.selectedIds).toEqual(new Set(["a1", "a3"]))
  })

  it("keeps previously known deselected IDs deselected across refreshes", () => {
    const once = syncActionSelection(selectionState(["a1"], ["a1", "a2"]), ["a1", "a2", "a3"])
    const twice = syncActionSelection(once, ["a1", "a2", "a3"])
    expect(once.selectedIds).toEqual(new Set(["a1", "a3"]))
    expect(twice.selectedIds).toEqual(new Set(["a1", "a3"]))
  })
})

describe("toggle helpers", () => {
  it("toggleActionSelection deselects a selected action", () => {
    const result = toggleActionSelection(selectionState(["a1", "a2", "a3"]), "a2")
    expect(result.selectedIds).toEqual(new Set(["a1", "a3"]))
    expect(result.knownIds).toEqual(new Set(["a1", "a2", "a3"]))
  })

  it("toggleActionSelection re-selects a deselected action", () => {
    const result = toggleActionSelection(selectionState(["a1", "a3"], ["a1", "a2", "a3"]), "a2")
    expect(result.selectedIds).toEqual(new Set(["a1", "a2", "a3"]))
  })

  it("toggleAllSelection deselects everything when all are selected", () => {
    const result = toggleAllSelection(selectionState(["a1", "a2", "a3"]), ["a1", "a2", "a3"])
    expect(result.selectedIds.size).toBe(0)
    expect(result.knownIds).toEqual(new Set(["a1", "a2", "a3"]))
  })

  it("toggleAllSelection selects everything when some are deselected", () => {
    const result = toggleAllSelection(selectionState(["a1"], ["a1", "a2", "a3"]), ["a1", "a2", "a3"])
    expect(result.selectedIds).toEqual(new Set(["a1", "a2", "a3"]))
    expect(result.knownIds).toEqual(new Set(["a1", "a2", "a3"]))
  })
})

describe("useActionSelection", () => {
  it("preserves manual deselection across rerenders and auto-selects new actions", () => {
    const { result, rerender } = renderHook(
      ({ actions }) => useActionSelection(actions),
      {
        initialProps: {
          actions: [{ id: "a1" }, { id: "a2" }],
        },
      },
    )

    expect(result.current.selectedIdArray).toEqual(["a1", "a2"])

    act(() => {
      result.current.toggleAction("a2")
    })

    expect(result.current.selectedIdArray).toEqual(["a1"])

    rerender({
      actions: [{ id: "a1" }, { id: "a2" }, { id: "a3" }],
    })

    expect(result.current.selectedIdArray).toEqual(["a1", "a3"])

    rerender({
      actions: [{ id: "a1" }, { id: "a2" }, { id: "a3" }],
    })

    expect(result.current.selectedIdArray).toEqual(["a1", "a3"])
  })
})
