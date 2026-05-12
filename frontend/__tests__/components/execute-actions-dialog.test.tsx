import { render, screen, waitFor } from "@testing-library/react"
import { describe, expect, it, vi } from "vitest"
import { ExecuteActionsDialog } from "@/components/execute-actions-dialog"

const dryRunActionsMock = vi.fn()
const estimateImpactMock = vi.fn()

vi.mock("@/lib/executions-api", () => ({
  dryRunActions: (...args: unknown[]) => dryRunActionsMock(...args),
  estimateImpact: (...args: unknown[]) => estimateImpactMock(...args),
}))

describe("ExecuteActionsDialog", () => {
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
})
