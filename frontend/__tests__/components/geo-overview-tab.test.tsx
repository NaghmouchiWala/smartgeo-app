import { render, waitFor } from "@testing-library/react"
import { beforeEach, describe, expect, it, vi } from "vitest"
import { GeoOverviewTab } from "@/components/geo-overview-tab"

const getGeoOverviewMock = vi.fn()
const getGeoPagesMock = vi.fn()
const getGeoOpportunitiesMock = vi.fn()
const getGeoActionsSummaryMock = vi.fn()

vi.mock("@/lib/geo-api", () => ({
  getGeoOverview: (...args: unknown[]) => getGeoOverviewMock(...args),
  getGeoPages: (...args: unknown[]) => getGeoPagesMock(...args),
  getGeoOpportunities: (...args: unknown[]) => getGeoOpportunitiesMock(...args),
  getGeoActionsSummary: (...args: unknown[]) => getGeoActionsSummaryMock(...args),
}))

describe("GeoOverviewTab", () => {
  beforeEach(() => {
    getGeoOverviewMock.mockReset()
    getGeoPagesMock.mockReset()
    getGeoOpportunitiesMock.mockReset()
    getGeoActionsSummaryMock.mockReset()

    getGeoOverviewMock.mockResolvedValue({
      data: {
        projectId: "project-1",
        pagesAnalyzed: 1,
        promptTestCoverageRatio: 1,
        averageScores: {
          geoTotalScore: 60,
          answerFirst: 55,
          citationReadiness: 50,
          entityCoverage: 58,
          freshness: 52,
          structure: 65,
        },
        scoreDistribution: [],
        intentsDistribution: [],
      },
      error: null,
      status: 200,
    })
    getGeoPagesMock.mockResolvedValue({
      data: {
        items: [],
        total: 0,
        limit: 20,
        offset: 0,
      },
      error: null,
      status: 200,
    })
    getGeoOpportunitiesMock.mockResolvedValue({
      data: {
        items: [],
        total: 0,
        limit: 20,
        offset: 0,
      },
      error: null,
      status: 200,
    })
    getGeoActionsSummaryMock.mockResolvedValue({
      data: {
        projectId: "project-1",
        pendingGeoActions: 7,
        topGeoActionTypes: [{ type: "ADD_TLDR_SUMMARY", count: 4 }],
      },
      error: null,
      status: 200,
    })
  })

  it("loads GEO action aggregates from the dedicated summary endpoint helper", async () => {
    render(<GeoOverviewTab projectId="project-1" />)

    await waitFor(() => {
      expect(getGeoActionsSummaryMock).toHaveBeenCalledWith("project-1")
    })
  })
})
