import { render, screen, waitFor } from "@testing-library/react"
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
    fetchJSONMock.mockImplementation((path: string) => {
      if (path.endsWith("/stats/overview")) {
        return Promise.resolve({
          data: { seo_health_score: 64 },
          error: null,
          status: 200,
        })
      }
      return Promise.resolve({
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
          unreliable_audit_pages: 1,
          suppressed_issues_total: 3,
          issue_visibility: {
            listed_issues_total: 2,
            hidden_issues_total: 3,
            unreliable_pages: 1,
            hidden_by_reason: [
              {
                code: "unreliable_snapshot",
                label: "Page evidence was not reliable enough",
                count: 3,
              },
            ],
          },
        },
        error: null,
        status: 200,
      })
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
    expect(fetchJSONMock).toHaveBeenCalledWith(
      "/projects/project-1/stats/overview",
    )
    expect(screen.getByText("64")).toBeInTheDocument()
    expect(screen.getByText("Matches the Summary score")).toBeInTheDocument()
    expect(screen.getByText("Ready to Review")).toBeInTheDocument()
    expect(screen.getByText("Issues worth checking from the latest audit")).toBeInTheDocument()
    expect(screen.getByText("Kept after quality check")).toBeInTheDocument()
    expect(screen.getByText("Audit Results")).toBeInTheDocument()
    expect(screen.getByText("What the audit found, grouped, and kept for review")).toBeInTheDocument()
    expect(screen.getByText("Found by audit")).toBeInTheDocument()
    expect(screen.getByText("Grouped together")).toBeInTheDocument()
    expect(screen.getByText("Hidden by safety checks")).toBeInTheDocument()
    expect(screen.getByText("Ready to review")).toBeInTheDocument()
    expect(screen.getByText("Quality check result")).toBeInTheDocument()
    expect(screen.getByText("Audit quality note")).toBeInTheDocument()
    expect(screen.getByText(/3 page issues were hidden because the audit evidence was not reliable enough/)).toBeInTheDocument()
    expect(screen.getByText("Page evidence was not reliable enough: 3")).toBeInTheDocument()
    expect(screen.getByText(/of listed issues/)).toBeInTheDocument()
    expect(screen.queryByText("Suppressed")).not.toBeInTheDocument()
    expect(screen.queryByText("Detected")).not.toBeInTheDocument()
    expect(screen.queryByText("Raw")).not.toBeInTheDocument()
    expect(screen.queryByText("unreliable_snapshot")).not.toBeInTheDocument()
    expect(screen.queryByText("Raw findings")).not.toBeInTheDocument()
    expect(screen.queryByText("Safety gate result")).not.toBeInTheDocument()
    expect(screen.queryByText("Pages with fatal indexability issues")).not.toBeInTheDocument()
    expect(screen.queryByText("Priority Issues")).not.toBeInTheDocument()
  })
})
