import { fireEvent, render, screen, waitFor } from "@testing-library/react"
import { beforeEach, describe, expect, it, vi } from "vitest"
import { ExecutionTimeline } from "@/components/execution-timeline"

const getExecutionTimelineMock = vi.fn()
const cancelScheduledExecutionMock = vi.fn()
const fetchJSONMock = vi.fn()
const toastMock = vi.fn()

vi.mock("@/lib/executions-api", async () => {
  const actual = await vi.importActual<typeof import("@/lib/executions-api")>("@/lib/executions-api")
  return {
    ...actual,
    getExecutionTimeline: (...args: unknown[]) => getExecutionTimelineMock(...args),
    cancelScheduledExecution: (...args: unknown[]) => cancelScheduledExecutionMock(...args),
  }
})

vi.mock("@/hooks/use-toast", () => ({
  useToast: () => ({ toast: toastMock }),
}))

vi.mock("@/lib/api-client", () => ({
  fetchJSON: (...args: unknown[]) => fetchJSONMock(...args),
}))

vi.mock("@/components/rollback-dialog", () => ({
  RollbackDialog: () => null,
}))

describe("ExecutionTimeline", () => {
  beforeEach(() => {
    getExecutionTimelineMock.mockReset()
    cancelScheduledExecutionMock.mockReset()
    fetchJSONMock.mockReset()
    toastMock.mockReset()
  })

  it("shows a reconcile badge and operator warning for reconcile-needed executions", async () => {
    getExecutionTimelineMock.mockResolvedValue({
      items: [
        {
          id: "exec-1",
          action_id: "action-1",
          page_id: "page-1",
          url: "https://example.com/page",
          action_type: "UPDATE_TITLE",
          status: "APPLY_FAILED",
          created_at: "2026-04-13T00:00:00Z",
          updated_at: "2026-04-13T00:01:00Z",
          reconcile_needed: true,
          error_detail: "Remote apply succeeded but local update failed: Simulated read-after-write timeout",
        },
      ],
      total: 1,
    })

    render(<ExecutionTimeline projectId="project-1" />)

    await waitFor(() => {
      expect(screen.getByText("Reconcile")).toBeInTheDocument()
    })

    expect(
      screen.getByText("Manual reconciliation needed. SmartGEO could not confirm the final CMS state for this execution."),
    ).toBeInTheDocument()
    expect(
      screen.getByText(
        "SmartGEO could not confirm the final local state after publishing. Check the live CMS item before retrying or repairing this execution.",
      ),
    ).toBeInTheDocument()
  })

  it("refreshes parent state and uses a precise message after cancelling a scheduled publish", async () => {
    const onExecutionChanged = vi.fn()
    getExecutionTimelineMock.mockResolvedValue({
      items: [
        {
          id: "exec-scheduled",
          action_id: "action-1",
          page_id: "page-1",
          url: "https://example.com/page",
          action_type: "UPDATE_TITLE",
          status: "SCHEDULED",
          created_at: "2026-04-13T00:00:00Z",
          updated_at: "2026-04-13T00:01:00Z",
        },
      ],
      total: 1,
    })
    cancelScheduledExecutionMock.mockResolvedValue({ execution_id: "exec-scheduled", action_id: "action-1", status: "CANCELLED" })

    render(<ExecutionTimeline projectId="project-1" onExecutionChanged={onExecutionChanged} />)

    fireEvent.click(await screen.findByRole("button", { name: /cancel scheduled publish/i }))

    await waitFor(() => {
      expect(cancelScheduledExecutionMock).toHaveBeenCalledWith("project-1", "exec-scheduled")
      expect(onExecutionChanged).toHaveBeenCalled()
    })
    expect(toastMock).toHaveBeenCalledWith({
      title: "Scheduled publish cancelled",
      description: "The schedule was removed. Publish eligibility will refresh from the latest action state.",
    })
  })

  it("explains rolled back changes and lets users publish again or remove approval", async () => {
    const onPublishAgain = vi.fn()
    const onExecutionChanged = vi.fn()
    getExecutionTimelineMock.mockResolvedValue({
      items: [
        {
          id: "exec-rolled-back",
          action_id: "action-1",
          page_id: "page-1",
          url: "https://example.com/page",
          action_type: "UPDATE_META_DESCRIPTION",
          action_approved: true,
          status: "ROLLED_BACK",
          created_at: "2026-04-13T00:00:00Z",
          updated_at: "2026-04-13T00:01:00Z",
        },
      ],
      total: 1,
    })
    fetchJSONMock.mockResolvedValue({ data: { id: "action-1", status: "PROPOSED" } })

    render(
      <ExecutionTimeline
        projectId="project-1"
        onExecutionChanged={onExecutionChanged}
        onPublishAgain={onPublishAgain}
      />,
    )

    expect(await screen.findByText("Reverted, can be published again")).toBeInTheDocument()

    fireEvent.click(screen.getByRole("button", { name: /publish again/i }))
    expect(onPublishAgain).toHaveBeenCalledWith("action-1")

    fireEvent.click(screen.getByRole("button", { name: /remove approval/i }))
    await waitFor(() => {
      expect(fetchJSONMock).toHaveBeenCalledWith("/actions/action-1/reopen", {}, { method: "POST" })
      expect(onExecutionChanged).toHaveBeenCalled()
    })
    expect(toastMock).toHaveBeenCalledWith({
      title: "Approval removed",
      description: "The recommendation is back in review. Nothing was changed on WordPress.",
    })
  })
})
