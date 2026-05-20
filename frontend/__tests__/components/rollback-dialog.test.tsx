import { render, screen } from "@testing-library/react"
import { describe, expect, it, vi } from "vitest"
import { RollbackDialog } from "@/components/rollback-dialog"

vi.mock("@/lib/executions-api", () => ({
  rollbackExecution: vi.fn(),
}))

describe("RollbackDialog", () => {
  it("explains that rollback restores the previous live WordPress value", () => {
    render(
      <RollbackDialog
        projectId="project-1"
        executionId="execution-1"
        open
        onOpenChange={vi.fn()}
        onSuccess={vi.fn()}
      />,
    )

    expect(screen.getByRole("heading", { name: /revert published change/i })).toBeInTheDocument()
    expect(screen.getByText(/restore the previous wordpress value/i)).toBeInTheDocument()
    expect(screen.getByText(/this updates the live site/i)).toBeInTheDocument()
    expect(screen.getByText(/if the previous value was empty, the field will be cleared/i)).toBeInTheDocument()
  })
})
