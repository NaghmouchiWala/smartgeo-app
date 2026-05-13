import { render, waitFor } from "@testing-library/react"
import { beforeEach, describe, expect, it, vi } from "vitest"
import { DashboardOverviewTab } from "@/components/dashboard-overview-tab"

const fetchJSONMock = vi.fn()
const pushMock = vi.fn()

vi.mock("@/lib/api-client", () => ({
  fetchJSON: (...args: unknown[]) => fetchJSONMock(...args),
}))

vi.mock("next/navigation", () => ({
  useRouter: () => ({
    push: pushMock,
  }),
}))

describe("DashboardOverviewTab", () => {
  beforeEach(() => {
    global.ResizeObserver = class ResizeObserver {
      observe() {}
      unobserve() {}
      disconnect() {}
    } as typeof ResizeObserver
    pushMock.mockReset()
    fetchJSONMock.mockReset()
    fetchJSONMock.mockImplementation(async (path: string) => {
      if (path.includes("/stats/overview")) {
        return {
          data: {
            seo_health_score: 82,
            kpis: {
              pending_actions: 12,
              approved_actions: 4,
              applied_actions: 6,
              total_clicks: 120,
              total_impressions: 900,
              avg_priority_score: 67,
            },
            recommendation_metrics: {
              pending_actions: 12,
              approved_actions: 4,
              applied_actions: 6,
              avg_priority_score: 67,
              ready_to_publish_actions: 2,
              blocked_reaudit_actions: 1,
              blocked_quality_gate_actions: 1,
              manual_review_actions: 0,
            },
            traffic_trend: [],
            issues_by_type: [{ type: "UPDATE_TITLE", count: 8 }],
            quick_wins: [],
            indexability_summary: { blocked: 0, at_risk: 1, indexable: 20 },
            measured_impact: null,
            search_visibility: null,
          },
          error: null,
          status: 200,
        }
      }
      if (path.includes("/actions/prioritized")) {
        return {
          data: { items: [], total: 0 },
          error: null,
          status: 200,
        }
      }
      throw new Error(`Unexpected path: ${path}`)
    })
  })

  it("loads overview stats plus a small top-actions slice instead of a bulk fetch", async () => {
    render(<DashboardOverviewTab projectId="project-1" refreshTrigger={0} />)

    await waitFor(() => {
      expect(fetchJSONMock).toHaveBeenCalledWith(
        "/projects/project-1/actions/prioritized",
        expect.objectContaining({
          status: "PROPOSED",
          limit: 10,
          offset: 0,
        }),
      )
      expect(fetchJSONMock).toHaveBeenCalledWith(
        "/projects/project-1/stats/overview",
      )
    })

    expect(fetchJSONMock).not.toHaveBeenCalledWith(
      "/projects/project-1/actions/prioritized",
      expect.objectContaining({ limit: 2000 }),
    )

    await waitFor(() => {
      expect(document.body).toHaveTextContent("2 approved changes are blocked by safety or review checks")
      expect(document.body).toHaveTextContent("2")
    })
  })
})
