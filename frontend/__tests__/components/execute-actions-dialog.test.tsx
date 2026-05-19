import { render, screen, waitFor } from "@testing-library/react"
import { beforeEach, describe, expect, it, vi } from "vitest"
import { ExecuteActionsDialog } from "@/components/execute-actions-dialog"

const dryRunActionsMock = vi.fn()
const estimateImpactMock = vi.fn()

vi.mock("@/lib/executions-api", () => ({
  dryRunActions: (...args: unknown[]) => dryRunActionsMock(...args),
  estimateImpact: (...args: unknown[]) => estimateImpactMock(...args),
}))

describe("ExecuteActionsDialog", () => {
  beforeEach(() => {
    dryRunActionsMock.mockReset()
    estimateImpactMock.mockReset()
  })

  it("treats already claimed dry-run results as blocked", async () => {
    dryRunActionsMock.mockResolvedValueOnce({
      results: [
        {
          action_id: "action-1",
          status: "SKIPPED_ALREADY_CLAIMED",
          error: "Already scheduled elsewhere",
        },
      ],
    })
    estimateImpactMock.mockResolvedValueOnce(null)

    render(
      <ExecuteActionsDialog
        projectId="project-1"
        actionIds={["action-1"]}
        open
        onOpenChange={() => undefined}
        onExecute={async () => undefined}
        onSchedule={async () => undefined}
      />,
    )

    await waitFor(() => {
      expect(dryRunActionsMock).toHaveBeenCalledWith("project-1", ["action-1"])
    })

    expect(await screen.findByText(/already scheduled or running/i)).toBeInTheDocument()
    expect(screen.queryByText(/still need manual work or approval/i)).not.toBeInTheDocument()
    expect(screen.getByRole("button", { name: /publish now/i })).toBeDisabled()
    expect(screen.getByRole("button", { name: /schedule/i })).toBeDisabled()
  })

  it("does not estimate impact or enable publishing when preview is blocked", async () => {
    dryRunActionsMock.mockResolvedValueOnce({
      results: [
        {
          action_id: "action-1",
          status: "ERROR",
          error: "No CMS mapping found for action page",
        },
      ],
    })

    render(
      <ExecuteActionsDialog
        projectId="project-1"
        actionIds={["action-1"]}
        open
        onOpenChange={() => undefined}
        onExecute={async () => undefined}
        onSchedule={async () => undefined}
      />,
    )

    expect(await screen.findByRole("heading", { name: /changes need attention/i })).toBeInTheDocument()
    expect(screen.getByText("1 change could not be previewed.")).toBeInTheDocument()
    expect(screen.getByText("SmartGEO has not matched this page to a WordPress item yet.")).toBeInTheDocument()
    expect(estimateImpactMock).not.toHaveBeenCalled()
    expect(screen.getByRole("button", { name: /publish now/i })).toBeDisabled()
    expect(screen.getByRole("button", { name: /schedule/i })).toBeDisabled()
  })
})
