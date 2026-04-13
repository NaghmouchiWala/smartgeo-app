import { fireEvent, render, screen, waitFor } from "@testing-library/react"
import { describe, expect, it, vi, beforeEach } from "vitest"
import { DashboardDeployTab } from "@/components/dashboard-deploy-tab"

const fetchJSONMock = vi.fn()
const getCmsStatusMock = vi.fn()
const applyActionsMock = vi.fn()
const scheduleActionsMock = vi.fn()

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
  }
}

describe("DashboardDeployTab", () => {
  beforeEach(() => {
    fetchJSONMock.mockReset()
    getCmsStatusMock.mockReset()
    applyActionsMock.mockReset()
    scheduleActionsMock.mockReset()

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
  })

  it("freezes the reviewed action ids while the approved list refreshes", async () => {
    let approvedItems = [
      approvedAction("a1", "https://example.com/a1"),
      approvedAction("a2", "https://example.com/a2"),
    ]

    fetchJSONMock.mockImplementation(async (path: string) => {
      if (path === "/actions/prioritized") {
        return { data: { items: approvedItems }, error: null, status: 200 }
      }
      throw new Error(`Unexpected path: ${path}`)
    })

    const { container, rerender } = render(<DashboardDeployTab projectId="project-1" refreshTrigger={0} />)

    await screen.findByText("Approved changes")
    await screen.findByText("2 changes ready to publish")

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
            cms_resource_type: "product",
          },
        ],
      },
      error: null,
      status: 200,
    })

    render(<DashboardDeployTab projectId="project-1" refreshTrigger={0} />)

    await screen.findByText("Approved changes")
    await screen.findByText("Product meta description updates stay manual for now because SmartGEO blocks one-click publishing on WooCommerce products.")
    expect(screen.getByText("All approved changes still need manual work. No one-click publishing is available yet.")).toBeInTheDocument()
    expect(screen.getByRole("button", { name: /review & publish/i })).toBeDisabled()
  })
})
