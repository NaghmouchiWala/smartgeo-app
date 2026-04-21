import { render, waitFor } from "@testing-library/react"
import { beforeEach, describe, expect, it, vi } from "vitest"
import { DashboardAuditTab } from "@/components/dashboard-audit-tab"

const fetchJSONMock = vi.fn()

vi.mock("@/lib/api-client", () => ({
  fetchJSON: (...args: unknown[]) => fetchJSONMock(...args),
}))

describe("DashboardAuditTab", () => {
  beforeEach(() => {
    global.ResizeObserver = class ResizeObserver {
      observe() {}
      unobserve() {}
      disconnect() {}
    } as typeof ResizeObserver
    fetchJSONMock.mockReset()
  })

  it("uses audit summary as the primary source and skips prioritized actions when issue details are present", async () => {
    fetchJSONMock.mockResolvedValue({
      data: {
        audit_score: 78,
        issues_by_severity: [
          { severity: "fatal", count: 0 },
          { severity: "critical", count: 0 },
          { severity: "high", count: 1 },
          { severity: "medium", count: 2 },
          { severity: "low", count: 3 },
        ],
        issue_details: [
          { id: "missing_title", severity: "high", affected_pages: 2 },
        ],
        indexability_summary: { blocked: 0, at_risk: 1, indexable: 9 },
        action_candidates_total: 10,
        action_surfaced_total: 6,
        action_suppressed_total: 4,
      },
      error: null,
      status: 200,
    })

    render(<DashboardAuditTab projectId="project-1" />)

    await waitFor(() => {
      expect(fetchJSONMock).toHaveBeenCalledWith(
        "/projects/project-1/audit/summary",
      )
    })

    expect(fetchJSONMock).not.toHaveBeenCalledWith(
      "/projects/project-1/actions/prioritized",
      expect.anything(),
    )
  })
})
