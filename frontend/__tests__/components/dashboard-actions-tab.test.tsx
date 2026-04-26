import { fireEvent, render, screen, waitFor } from "@testing-library/react"
import userEvent from "@testing-library/user-event"
import { beforeEach, describe, expect, it, vi } from "vitest"
import { DashboardActionsTab } from "@/components/dashboard-actions-tab"

const fetchJSONMock = vi.fn()

vi.mock("@/lib/api-client", () => ({
  fetchJSON: (...args: unknown[]) => fetchJSONMock(...args),
}))

function makeAction(id: string) {
  return {
    id,
    page_id: `page-${id}`,
    url: `https://example.com/${id}`,
    type: "UPDATE_TITLE",
    status: "PROPOSED",
    priority_score: 88,
    updated_at: "2026-04-18T00:00:00Z",
    created_at: "2026-04-18T00:00:00Z",
    problem_summary: "Title needs improvement",
  }
}

describe("DashboardActionsTab", () => {
  beforeEach(() => {
    vi.useRealTimers()
    fetchJSONMock.mockReset()
    fetchJSONMock.mockImplementation(async (_path: string, params?: { status?: string }) => {
      if (params?.status === "APPROVED") {
        return {
          data: {
            items: [
              {
                ...makeAction("approved-1"),
                status: "APPROVED",
              },
            ],
            total: 1,
            status_counts: { ALL: 121, PROPOSED: 120, APPROVED: 1, REJECTED: 0, APPLIED: 0 },
          },
          error: null,
          status: 200,
        }
      }

      return {
        data: {
          items: Array.from({ length: 50 }, (_, index) => makeAction(`action-${index + 1}`)),
          total: 120,
          status_counts: { ALL: 121, PROPOSED: 120, APPROVED: 1, REJECTED: 0, APPLIED: 0 },
        },
        error: null,
        status: 200,
      }
    })
  })

  it("uses server pagination and debounced server search", async () => {
    render(<DashboardActionsTab projectId="project-1" refreshTrigger={0} />)

    fireEvent.click(screen.getByTitle("List view"))

    await waitFor(() => {
      expect(fetchJSONMock).toHaveBeenCalledWith(
        "/projects/project-1/actions/prioritized",
        expect.objectContaining({
          status: "ALL",
          limit: 50,
          offset: 0,
          search: "",
          sort_by: "priority_score",
          sort_dir: "desc",
        }),
      )
    })

    fireEvent.click(await screen.findByRole("button", { name: "2" }))

    await waitFor(() => {
      expect(fetchJSONMock).toHaveBeenLastCalledWith(
        "/projects/project-1/actions/prioritized",
        expect.objectContaining({
          offset: 50,
        }),
      )
    })

    fireEvent.change(screen.getByPlaceholderText("Search page URL or recommendation..."), {
      target: { value: "battery" },
    })
    await new Promise((resolve) => setTimeout(resolve, 350))

    await waitFor(() => {
      expect(fetchJSONMock).toHaveBeenLastCalledWith(
        "/projects/project-1/actions/prioritized",
        expect.objectContaining({
          offset: 0,
          search: "battery",
        }),
      )
    })
  })

  it("groups across filtered results without page-local pagination", async () => {
    render(<DashboardActionsTab projectId="project-1" refreshTrigger={0} />)

    await waitFor(() => {
      expect(fetchJSONMock).toHaveBeenCalledWith(
        "/projects/project-1/actions/prioritized",
        expect.objectContaining({
          limit: 100,
          offset: 0,
        }),
      )
    })

    expect(screen.queryByRole("button", { name: "2" })).not.toBeInTheDocument()
    expect(screen.getByText(/grouped across filtered results/i)).toBeInTheDocument()
  })

  it("labels approved actions truthfully instead of ready-to-publish", async () => {
    const user = userEvent.setup()
    render(<DashboardActionsTab projectId="project-1" refreshTrigger={0} />)

    await waitFor(() => {
      expect(fetchJSONMock).toHaveBeenCalled()
    })

    expect(screen.getByRole("tab", { name: /approved/i })).toBeInTheDocument()
    expect(screen.queryByRole("tab", { name: /^ready$/i })).not.toBeInTheDocument()

    await user.click(screen.getByRole("tab", { name: /approved/i }))

    await waitFor(() => {
      expect(fetchJSONMock).toHaveBeenLastCalledWith(
        "/projects/project-1/actions/prioritized",
        expect.objectContaining({
          status: "APPROVED",
        }),
      )
      expect(screen.getByRole("tab", { name: /approved/i })).toHaveAttribute("data-state", "active")
      expect(screen.getByText("Publish").closest("div")).toHaveTextContent(
        "Approved actions can still include items that are already scheduled or running. Use Publish for one-click-ready execution state.",
      )
    })
  })
})
