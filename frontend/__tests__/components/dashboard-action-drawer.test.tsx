import { render, screen, waitFor } from "@testing-library/react"
import { describe, expect, it, vi, beforeEach } from "vitest"
import { DashboardActionDrawer } from "@/components/dashboard-action-drawer"

const getPageAuditHistoryMock = vi.fn()

vi.mock("@/lib/audit-api", () => ({
  getPageAuditHistory: (...args: unknown[]) => getPageAuditHistoryMock(...args),
}))

describe("DashboardActionDrawer", () => {
  beforeEach(() => {
    getPageAuditHistoryMock.mockReset()
  })

  it("uses the most recent history point for the latest audit card", async () => {
    getPageAuditHistoryMock.mockResolvedValue({
      page_id: "page-1",
      limit: 3,
      items: [],
      series: [
        {
          created_at: "2026-04-10T00:00:00Z",
          score: 71,
          score_delta_from_previous: null,
          issues_count: 6,
          actions_count: 5,
        },
        {
          created_at: "2026-04-15T00:00:00Z",
          score: 88,
          score_delta_from_previous: 17,
          issues_count: 2,
          actions_count: 1,
        },
      ],
    })

    render(
      <DashboardActionDrawer
        action={{
          id: "action-1",
          page_id: "page-1",
          url: "https://example.com/page-1",
          type: "UPDATE_TITLE",
          status: "PROPOSED",
          priority_score: 80,
          updated_at: "2026-04-15T00:00:00Z",
          created_at: "2026-04-15T00:00:00Z",
          payload: { current: "Old", proposed: "New" },
        }}
        isOpen={true}
        onClose={() => {}}
      />,
    )

    await waitFor(() => {
      expect(screen.getByText("Score 88")).toBeInTheDocument()
    })
    expect(screen.getByText("Delta +17")).toBeInTheDocument()
    expect(screen.getByText("2")).toBeInTheDocument()
    expect(screen.getByText("1")).toBeInTheDocument()
  })
})
