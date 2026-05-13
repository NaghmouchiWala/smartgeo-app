import { fireEvent, render, screen, waitFor } from "@testing-library/react"
import { describe, expect, it, vi, beforeEach } from "vitest"
import { DashboardDeployTab } from "@/components/dashboard-deploy-tab"

const fetchJSONMock = vi.fn()
const getCmsStatusMock = vi.fn()
const applyActionsMock = vi.fn()
const scheduleActionsMock = vi.fn()
const getProjectExecutionsMock = vi.fn()

vi.mock("@/lib/api-client", () => ({
  fetchJSON: (...args: unknown[]) => fetchJSONMock(...args),
}))

vi.mock("@/lib/connections-api", () => ({
  getCmsStatus: (...args: unknown[]) => getCmsStatusMock(...args),
}))

vi.mock("@/lib/executions-api", async () => {
  const actual = await vi.importActual<typeof import("@/lib/executions-api")>("@/lib/executions-api")
  return {
    ...actual,
    applyActions: (...args: unknown[]) => applyActionsMock(...args),
    scheduleActions: (...args: unknown[]) => scheduleActionsMock(...args),
    getProjectExecutions: (...args: unknown[]) => getProjectExecutionsMock(...args),
  }
})

vi.mock("@/components/execute-actions-dialog", () => ({
  ExecuteActionsDialog: ({
    open,
    actionIds,
  }: {
    open: boolean
    actionIds: string[]
  }) =>
    open ? <div data-testid="execute-dialog">{actionIds.join(",")}</div> : null,
}))

vi.mock("@/components/execution-timeline", () => ({
  ExecutionTimeline: () => <div data-testid="execution-timeline" />,
}))

function approvedAction(id: string, url: string) {
  return {
    id,
    page_id: `page-${id}`,
    url,
    type: "UPDATE_TITLE",
    status: "APPROVED",
    priority_score: 80,
    updated_at: "2026-04-13T00:00:00Z",
    created_at: "2026-04-13T00:00:00Z",
    payload: { current: "Old", proposed: "New" },
    page_type: "article",
  }
}

describe("DashboardDeployTab", () => {
  beforeEach(() => {
    fetchJSONMock.mockReset()
    getCmsStatusMock.mockReset()
    applyActionsMock.mockReset()
    scheduleActionsMock.mockReset()
    getProjectExecutionsMock.mockReset()

    getCmsStatusMock.mockResolvedValue({
      data: {
        status: "CONNECTED",
        cms_type: "wordpress",
        base_url: "https://example.com",
        companion_installed: true,
        companion_compatible: true,
        companion_capabilities: ["companion_faq_render", "companion_jsonld_render"],
      },
      error: null,
      statusCode: 200,
    })
    getProjectExecutionsMock.mockResolvedValue({ items: [], total: 0 })
  })

  it("freezes the reviewed action ids while the approved list refreshes", async () => {
    let approvedItems = [
      approvedAction("a1", "https://example.com/a1"),
      approvedAction("a2", "https://example.com/a2"),
    ]

    fetchJSONMock.mockImplementation(async (path: string) => {
      if (path === "/projects/project-1/actions/prioritized") {
        return { data: { items: approvedItems, total: approvedItems.length }, error: null, status: 200 }
      }
      throw new Error(`Unexpected path: ${path}`)
    })

    const { container, rerender } = render(<DashboardDeployTab projectId="project-1" refreshTrigger={0} />)

    await screen.findByText("Approved changes")
    await screen.findByText("2 changes ready to publish")
    expect(fetchJSONMock).toHaveBeenCalledWith(
      "/projects/project-1/actions/prioritized",
      expect.objectContaining({
        status: "APPROVED",
        limit: 100,
        offset: 0,
        scan_scope: "latest_completed",
      }),
    )

    const secondActionCheckbox = container.querySelector("#action-a2")
    expect(secondActionCheckbox).not.toBeNull()
    fireEvent.click(secondActionCheckbox as Element)

    await waitFor(() => {
      expect(screen.getByText("1 of 2 selected")).toBeInTheDocument()
    })

    fireEvent.click(screen.getByRole("button", { name: /review & publish/i }))

    await waitFor(() => {
      expect(screen.getByTestId("execute-dialog")).toHaveTextContent("a1")
    })

    approvedItems = [
      approvedAction("a1", "https://example.com/a1"),
      approvedAction("a2", "https://example.com/a2"),
      approvedAction("a3", "https://example.com/a3"),
    ]

    rerender(<DashboardDeployTab projectId="project-1" refreshTrigger={1} />)

    await waitFor(() => {
      expect(screen.getByText("2 of 3 selected")).toBeInTheDocument()
    })

    expect(screen.getByTestId("execute-dialog")).toHaveTextContent("a1")
    expect(screen.getByTestId("execute-dialog")).not.toHaveTextContent("a3")
  })

  it("treats product meta-description actions as manual-only, not deployable", async () => {
    fetchJSONMock.mockResolvedValue({
      data: {
        items: [
          {
            ...approvedAction("meta1", "https://example.com/products/widget"),
            type: "UPDATE_META_DESCRIPTION",
            page_type: "product",
          },
        ],
        total: 1,
      },
      error: null,
      status: 200,
    })

    render(<DashboardDeployTab projectId="project-1" refreshTrigger={0} />)

    await screen.findByText("Approved changes")
    await screen.findByText("Product meta description updates stay manual for now because SmartGEO blocks one-click publishing on WooCommerce products.")
    await waitFor(() => {
      expect(screen.getByText("No ready one-click publishing actions are available on the latest scan.")).toBeInTheDocument()
      expect(screen.getByText("Approved changes that still need manual work")).toBeInTheDocument()
      expect(screen.getByRole("button", { name: /review & publish/i })).toBeDisabled()
    })
  })

  it("treats needs_reaudit actions as manual-only, not deployable", async () => {
    fetchJSONMock.mockResolvedValue({
      data: {
        items: [
          {
            ...approvedAction("stale1", "https://example.com/blog/stale"),
            needs_reaudit: true,
          },
        ],
        total: 1,
      },
      error: null,
      status: 200,
    })

    render(<DashboardDeployTab projectId="project-1" refreshTrigger={0} />)

    await screen.findByText("Approved changes")
    await waitFor(() => {
      expect(screen.getByText("No ready one-click publishing actions are available on the latest scan.")).toBeInTheDocument()
      expect(screen.getByText("Blocked by re-audit")).toBeInTheDocument()
      expect(screen.getByRole("button", { name: /review & publish/i })).toBeDisabled()
    })
  })

  it("treats quality-gated approved actions as safety-blocked, not deployable", async () => {
    fetchJSONMock.mockResolvedValue({
      data: {
        items: [
          {
            ...approvedAction("unsafe1", "https://example.com/blog/unsafe"),
            quality_gate: {
              visible: false,
              suppression_reason: "unsafe_payload",
              snapshot_reliable: true,
              payload_safe: false,
              publish_eligible: false,
            },
            write_policy: { mode: "auto_safe", safe: true },
          },
        ],
        total: 1,
      },
      error: null,
      status: 200,
    })

    render(<DashboardDeployTab projectId="project-1" refreshTrigger={0} />)

    await screen.findByText("Approved changes")
    await waitFor(() => {
      expect(screen.getByText("No ready one-click publishing actions are available on the latest scan.")).toBeInTheDocument()
      expect(screen.getByText("Blocked by safety checks")).toBeInTheDocument()
      expect(screen.getByRole("button", { name: /review & publish/i })).toBeDisabled()
    })
  })

  it("loads scheduled executions across pages before computing ready actions", async () => {
    fetchJSONMock.mockResolvedValue({
      data: {
        items: [approvedAction("late-scheduled", "https://example.com/late")],
        total: 1,
      },
      error: null,
      status: 200,
    })
    getProjectExecutionsMock.mockImplementation(
      async (_projectId: string, params?: { status?: string; limit?: number; offset?: number }) => {
        if (params?.status === "SCHEDULED" && (params?.offset ?? 0) === 0) {
          return {
            items: Array.from({ length: 100 }, (_, index) => ({
              id: `sched-${index}`,
              action_id: `dummy-${index}`,
              status: "SCHEDULED",
            })),
            total: 101,
          }
        }
        if (params?.status === "SCHEDULED" && (params?.offset ?? 0) === 100) {
          return {
            items: [{ id: "sched-target", action_id: "late-scheduled", status: "SCHEDULED" }],
            total: 101,
          }
        }
        return { items: [], total: 0 }
      },
    )

    render(<DashboardDeployTab projectId="project-1" refreshTrigger={0} />)

    await screen.findByText("Approved changes")
    await waitFor(() => {
      expect(screen.getByText("No ready one-click publishing actions are available on the latest scan.")).toBeInTheDocument()
      expect(
        screen.getByText((content) => content.includes("1 scheduled and 0 running action") && content.includes("excluded")),
      ).toBeInTheDocument()
    })
    expect(getProjectExecutionsMock).toHaveBeenCalledWith("project-1", { status: "SCHEDULED", limit: 100, offset: 0 })
    expect(getProjectExecutionsMock).toHaveBeenCalledWith("project-1", { status: "SCHEDULED", limit: 100, offset: 100 })
  })
})
