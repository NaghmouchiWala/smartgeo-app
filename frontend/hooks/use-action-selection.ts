import { useCallback, useEffect, useMemo, useState } from "react"

interface Identifiable {
  id: string
}

export interface ActionSelectionState {
  selectedIds: Set<string>
  knownIds: Set<string>
}

export function syncActionSelection(
  prev: ActionSelectionState,
  deployableIds: readonly string[],
): ActionSelectionState {
  const currentIds = new Set(deployableIds)

  if (prev.knownIds.size === 0 && deployableIds.length > 0) {
    return { selectedIds: currentIds, knownIds: currentIds }
  }

  const nextSelected = new Set<string>()

  for (const id of prev.selectedIds) {
    if (currentIds.has(id)) {
      nextSelected.add(id)
    }
  }

  for (const id of currentIds) {
    if (!prev.knownIds.has(id)) {
      nextSelected.add(id)
    }
  }

  const nextKnown = new Set(prev.knownIds)
  for (const id of currentIds) {
    nextKnown.add(id)
  }

  return { selectedIds: nextSelected, knownIds: nextKnown }
}

export function toggleActionSelection(prev: ActionSelectionState, id: string): ActionSelectionState {
  const nextSelected = new Set(prev.selectedIds)
  if (nextSelected.has(id)) {
    nextSelected.delete(id)
  } else {
    nextSelected.add(id)
  }

  const nextKnown = new Set(prev.knownIds)
  nextKnown.add(id)

  return { selectedIds: nextSelected, knownIds: nextKnown }
}

export function toggleAllSelection(prev: ActionSelectionState, deployableIds: readonly string[]): ActionSelectionState {
  const nextSelected =
    prev.selectedIds.size === deployableIds.length ? new Set<string>() : new Set(deployableIds)
  const nextKnown = new Set(prev.knownIds)
  for (const id of deployableIds) {
    nextKnown.add(id)
  }
  return { selectedIds: nextSelected, knownIds: nextKnown }
}

/**
 * Hook managing per-action selection state for the deploy tab.
 *
 * Guarantees:
 * - First load: all deployable actions are selected.
 * - Refresh: manual deselections are preserved; stale IDs are pruned.
 * - Newly appeared actions are auto-selected once.
 * - toggleAction / toggleAll provide stable callbacks.
 */
export function useActionSelection<T extends Identifiable>(deployableActions: T[]) {
  const [state, setState] = useState<ActionSelectionState>({
    selectedIds: new Set(),
    knownIds: new Set(),
  })

  const deployableIds = useMemo(() => deployableActions.map((action) => action.id), [deployableActions])

  useEffect(() => {
    setState((prev) => syncActionSelection(prev, deployableIds))
  }, [deployableIds])

  const toggleAction = useCallback((id: string) => {
    setState((prev) => toggleActionSelection(prev, id))
  }, [])

  const toggleAll = useCallback(() => {
    setState((prev) => toggleAllSelection(prev, deployableIds))
  }, [deployableIds])

  const allSelected = state.selectedIds.size === deployableIds.length && deployableIds.length > 0
  const selectedIdArray = useMemo(
    () => deployableIds.filter((id) => state.selectedIds.has(id)),
    [deployableIds, state.selectedIds],
  )

  return {
    selectedIds: state.selectedIds,
    selectedIdArray,
    toggleAction,
    toggleAll,
    allSelected,
  }
}
