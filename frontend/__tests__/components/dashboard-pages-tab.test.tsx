import { fireEvent, render, waitFor } from "@testing-library/react"
import { beforeEach, describe, expect, it, vi } from "vitest"
import { DashboardPagesTab } from "@/components/dashboard-pages-tab"

const fetchJSONMock = vi.fn()

vi.mock("@/lib/api-client", () => ({
  fetchJSON: (...args: unknown[]) => fetchJSONMock(...args),
}))

describe("DashboardPagesTab", () => {
  beforeEach(() => {
    vi.useRealTimers()
    fetchJSONMock.mockReset()
    fetchJSONMock.mockResolvedValue({
      data: {
        items: [
          {
            id: "page-1",
            url: "https://example.com/page-1",
            title: "Page 1",
            health_status: "good",
            seo_score: 84,
            issues_count: 1,
            clicks: 10,
            impressions: 50,
            position: 3.2,
          },
        ],
        total: 32,
        limit: 15,
        offset: 0,
        summary: {
          healthy: 10,
          needs_attention: 12,
          urgent: 10,
        },
      },
      error: null,
      status: 200,
    })
  })

  it("loads a single paginated pages endpoint instead of bulk pages/audits/actions fetches", async () => {
    render(<DashboardPagesTab projectId="project-1" onNavigateToCrawl={() => undefined} />)

    await waitFor(() => {
      expect(fetchJSONMock).toHaveBeenCalledWith(
        "/projects/project-1/pages",
        expect.objectContaining({
          limit: 15,
          offset: 0,
          search: "",
          sort_by: "seo_score",
          order: "desc",
        }),
      )
    })

    expect(fetchJSONMock).not.toHaveBeenCalledWith("/pages/", expect.anything())
    expect(fetchJSONMock).not.toHaveBeenCalledWith("/audit/", expect.anything())
    expect(fetchJSONMock).not.toHaveBeenCalledWith(
      "/projects/project-1/actions/prioritized",
      expect.anything(),
    )

    fireEvent.change(document.querySelector('input[placeholder="Search by URL or title..."]') as HTMLInputElement, {
      target: { value: "battery" },
    })
    await new Promise((resolve) => setTimeout(resolve, 350))

    await waitFor(() => {
      expect(fetchJSONMock).toHaveBeenLastCalledWith(
        "/projects/project-1/pages",
        expect.objectContaining({
          offset: 0,
          search: "battery",
        }),
      )
    })
  })
})
