import { fireEvent, render, screen, waitFor } from "@testing-library/react"
import userEvent from "@testing-library/user-event"
import { beforeEach, describe, expect, it, vi } from "vitest"
import { DashboardActionsTab } from "@/components/dashboard-actions-tab"

const fetchJSONMock = vi.fn()

vi.mock("@/lib/api-client", () => ({
  fetchJSON: (...args: unknown[]) => fetchJSONMock(...args),
}))

function makeAction(id: string, overrides: Record<string, unknown> = {}) {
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
    ...overrides,
  }
}

describe("DashboardActionsTab", () => {
  beforeEach(() => {
    vi.useRealTimers()
    fetchJSONMock.mockReset()
    fetchJSONMock.mockImplementation(async (path: string, params?: { status?: string }) => {
      if (path.endsWith("/observability/product-schema")) {
        return {
          data: {
            read_only: true,
            totals: {
              actions: 0,
              previews_with_jsonld: 0,
              offer_ready: 0,
              preview_only: 0,
              publishable: 0,
            },
            states: [],
            top_reasons: [],
            included_fields: [],
            excluded_fields: [],
          },
          error: null,
          status: 200,
        }
      }

      if (path.endsWith("/actions/prioritized/groups")) {
        if (params?.status === "APPROVED") {
          return {
            data: {
              groups: [
                {
                  type: "UPDATE_TITLE",
                  total: 1,
                  proposed_count: 0,
                  items: [{ ...makeAction("approved-1"), status: "APPROVED" }],
                  items_truncated: false,
                  proposed_action_ids: [],
                  proposed_action_ids_truncated: false,
                },
              ],
              total: 1,
              group_count: 1,
              status_counts: { ALL: 121, PROPOSED: 120, APPROVED: 1, REJECTED: 0, APPLIED: 0 },
            },
            error: null,
            status: 200,
          }
        }

        return {
          data: {
            groups: [
              {
                type: "UPDATE_TITLE",
                total: 120,
                proposed_count: 120,
                items: Array.from({ length: 50 }, (_, index) => makeAction(`action-${index + 1}`)),
                items_truncated: true,
                proposed_action_ids: Array.from({ length: 50 }, (_, index) => `action-${index + 1}`),
                reviewable_action_ids: Array.from({ length: 50 }, (_, index) => `action-${index + 1}`),
                proposed_action_ids_truncated: false,
                reviewable_action_type_counts: { UPDATE_TITLE: 50 },
              },
            ],
            total: 120,
            group_count: 1,
            status_counts: { ALL: 121, PROPOSED: 120, APPROVED: 1, REJECTED: 0, APPLIED: 0 },
          },
          error: null,
          status: 200,
        }
      }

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

  it("uses backend grouped counts instead of client-side overfetch", async () => {
    render(<DashboardActionsTab projectId="project-1" refreshTrigger={0} />)

    await waitFor(() => {
      expect(fetchJSONMock).toHaveBeenCalledWith(
        "/projects/project-1/actions/prioritized/groups",
          expect.objectContaining({
            items_per_group: 50,
            group_by: "business_outcome",
          }),
      )
    })

    expect(screen.queryByRole("button", { name: "2" })).not.toBeInTheDocument()
    expect(await screen.findByText(/grouped by business outcome/i)).toBeInTheDocument()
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
        "/projects/project-1/actions/prioritized/groups",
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

  it("keeps concrete action labels visible in grouped rows", async () => {
    fetchJSONMock.mockImplementation(async (path: string) => {
      if (path.endsWith("/actions/prioritized/groups")) {
        return {
          data: {
            groups: [
              {
                type: "category__/{slug}::product_category_growth::commerce_snippet_quality::UPDATE_META_DESCRIPTION",
                group_by: "template",
                group_label: "Category pages / Informatique",
                total: 1,
                proposed_count: 1,
                reviewable_count: 1,
                items: [
                  makeAction("meta-1", {
                    type: "UPDATE_META_DESCRIPTION",
                    value_summary: "Write a unique buyer-facing meta description",
                    business_context: {
                      title: "Improve commercial search snippets without inventing ROI",
                      business_reason: "Generic business context should not replace the concrete action.",
                    },
                  }),
                ],
                items_truncated: false,
                proposed_action_ids: ["meta-1"],
                reviewable_action_ids: ["meta-1"],
                proposed_action_ids_truncated: false,
                reviewable_action_type_counts: { UPDATE_META_DESCRIPTION: 1 },
              },
            ],
            total: 1,
            group_count: 1,
            status_counts: { ALL: 1, PROPOSED: 1, APPROVED: 0, REJECTED: 0, APPLIED: 0 },
          },
          error: null,
          status: 200,
        }
      }
      return {
        data: {
          items: [],
          total: 0,
          status_counts: { ALL: 1, PROPOSED: 1, APPROVED: 0, REJECTED: 0, APPLIED: 0 },
        },
        error: null,
        status: 200,
      }
    })

    render(<DashboardActionsTab projectId="project-1" refreshTrigger={0} />)

    expect(await screen.findByText("Improve meta description - Category pages / Informatique")).toBeInTheDocument()
    expect(screen.getAllByText("Improve meta description").length).toBeGreaterThan(0)
    expect(screen.getByText("Write a unique buyer-facing meta description")).toBeInTheDocument()
    expect(screen.queryByText("Improve commercial search snippets without inventing ROI")).not.toBeInTheDocument()
  })

  it("falls back from raw technical template labels", async () => {
    fetchJSONMock.mockImplementation(async (path: string) => {
      if (path.endsWith("/actions/prioritized/groups")) {
        return {
          data: {
            groups: [
              {
                type: "product__/produit/{slug}/{slug}/{slug}::product_category_growth::commerce_snippet_quality::UPDATE_META_DESCRIPTION",
                group_by: "template",
                group_label: "product /produit/*/*/*",
                total: 1,
                proposed_count: 1,
                reviewable_count: 1,
                items: [makeAction("meta-raw", { type: "UPDATE_META_DESCRIPTION", page_type: "product" })],
                items_truncated: false,
                proposed_action_ids: ["meta-raw"],
                reviewable_action_ids: ["meta-raw"],
                proposed_action_ids_truncated: false,
                reviewable_action_type_counts: { UPDATE_META_DESCRIPTION: 1 },
              },
            ],
            total: 1,
            group_count: 1,
            status_counts: { ALL: 1, PROPOSED: 1, APPROVED: 0, REJECTED: 0, APPLIED: 0 },
          },
          error: null,
          status: 200,
        }
      }
      return { data: { items: [], total: 0, status_counts: {} }, error: null, status: 200 }
    })

    render(<DashboardActionsTab projectId="project-1" refreshTrigger={0} />)

    expect(await screen.findByText("Product pages - Improve meta description")).toBeInTheDocument()
    expect(screen.queryByText("product /produit/*/*/*")).not.toBeInTheDocument()
  })

  it("requires confirmation before grouped bulk approve and reject", async () => {
    const user = userEvent.setup()
    const approve = vi.fn().mockResolvedValue(undefined)
    const reject = vi.fn().mockResolvedValue(undefined)

    render(
      <DashboardActionsTab
        projectId="project-1"
        refreshTrigger={0}
        onBatchApprove={approve}
        onBatchReject={reject}
      />,
    )

    await user.click(await screen.findByRole("button", { name: /approve/i }))
    expect(approve).not.toHaveBeenCalled()
    expect(screen.getByRole("alertdialog")).toHaveTextContent("Approve group actions?")
    expect(screen.getByRole("alertdialog")).toHaveTextContent("50 reviewable actions")
    await user.click(screen.getByRole("button", { name: /approve reviewable actions/i }))
    await waitFor(() => expect(approve).toHaveBeenCalledWith(expect.arrayContaining(["action-1"])))

    await user.click(await screen.findByRole("button", { name: /reject all/i }))
    expect(reject).not.toHaveBeenCalled()
    expect(screen.getByRole("alertdialog")).toHaveTextContent("Reject group actions?")
    await user.click(screen.getByRole("button", { name: /reject reviewable actions/i }))
    await waitFor(() => expect(reject).toHaveBeenCalledWith(expect.arrayContaining(["action-1"])))
  })

  it("shows page-level Search Console no-data state without raw technical labels", async () => {
    fetchJSONMock.mockImplementation(async (path: string) => {
      if (path.endsWith("/actions/prioritized/groups")) {
        return {
          data: {
            groups: [
              {
                type: "product_category_growth",
                group_by: "business_outcome",
                group_label: "Improve product and category pages",
                total: 1,
                proposed_count: 1,
                reviewable_count: 1,
                items: [
                  makeAction("search-console-1", {
                    type: "UPDATE_META_DESCRIPTION",
                    business_context: { no_gsc_mode: true },
                    search_console_status: "synced_no_page_data",
                    search_console_message: "No Search Console data for this page yet",
                  }),
                ],
                items_truncated: false,
                proposed_action_ids: ["search-console-1"],
                reviewable_action_ids: ["search-console-1"],
                proposed_action_ids_truncated: false,
                reviewable_action_type_counts: { UPDATE_META_DESCRIPTION: 1 },
              },
            ],
            total: 1,
            group_count: 1,
            status_counts: { ALL: 1, PROPOSED: 1, APPROVED: 0, REJECTED: 0, APPLIED: 0 },
          },
          error: null,
          status: 200,
        }
      }
      return { data: { items: [], total: 0, status_counts: {} }, error: null, status: 200 }
    })

    render(<DashboardActionsTab projectId="project-1" refreshTrigger={0} />)

    expect(await screen.findByText("No Search Console data for this page yet")).toBeInTheDocument()
    expect(screen.queryByText(/Connect GSC/i)).not.toBeInTheDocument()
    expect(screen.queryByText(/gsc_missing|manual_only|suppressed|raw|unknown/i)).not.toBeInTheDocument()
  })

  it("shows Product Schema groups as review-only batches instead of empty review groups", async () => {
    fetchJSONMock.mockImplementation(async (path: string) => {
      if (path.endsWith("/actions/prioritized/groups")) {
        return {
          data: {
            groups: [
              {
                type: "structured_data_quality",
                group_by: "business_outcome",
                group_label: "Improve structured data quality",
                total: 516,
                proposed_count: 516,
                reviewable_count: 0,
                items: [
                  makeAction("schema-1", {
                    type: "PRODUCT_SCHEMA_QUALITY",
                    page_type: "product",
                    automation_level: "manual_only",
                    value_summary: "Review Product/Offer JSON-LD against visible product data before publishing.",
                  }),
                ],
                items_truncated: true,
                proposed_action_ids: [],
                reviewable_action_ids: [],
                proposed_action_ids_truncated: false,
                action_type_counts: { PRODUCT_SCHEMA_QUALITY: 516 },
                reviewable_action_type_counts: {},
              },
            ],
            total: 516,
            group_count: 1,
            status_counts: { ALL: 516, PROPOSED: 516, APPROVED: 0, REJECTED: 0, APPLIED: 0 },
          },
          error: null,
          status: 200,
        }
      }
      return { data: { items: [], total: 0, status_counts: {} }, error: null, status: 200 }
    })

    render(<DashboardActionsTab projectId="project-1" refreshTrigger={0} onBatchApprove={vi.fn()} />)

    expect(await screen.findByText("Review-only batch")).toBeInTheDocument()
    expect(screen.getByText("Product schema previews are ready to check")).toBeInTheDocument()
    expect(screen.getByText(/516 Improve product schema/i)).toBeInTheDocument()
    expect(screen.queryByText("No items pending review")).not.toBeInTheDocument()
    expect(screen.queryByRole("button", { name: /approve/i })).not.toBeInTheDocument()
  })

  it("shows Product Schema diagnostics and focuses review previews", async () => {
    const user = userEvent.setup()

    fetchJSONMock.mockImplementation(async (path: string, params?: { action_type?: string }) => {
      if (path.endsWith("/observability/product-schema")) {
        return {
          data: {
            read_only: true,
            totals: {
              actions: 516,
              previews_with_jsonld: 516,
              offer_ready: 516,
              preview_only: 516,
              publishable: 0,
            },
            states: [{ key: "ready_for_schema_review", label: "Ready for schema review", count: 516 }],
            top_reasons: [],
            included_fields: [{ key: "Offer.price", count: 516 }],
            excluded_fields: [{ key: "AggregateRating", count: 516 }],
          },
          error: null,
          status: 200,
        }
      }

      if (path.endsWith("/actions/prioritized/groups")) {
        return {
          data: {
            groups: [
              {
                type: "structured_data_quality",
                group_by: "business_outcome",
                group_label: "Improve structured data quality",
                total: 516,
                proposed_count: 516,
                reviewable_count: 0,
                items: [
                  makeAction("schema-1", {
                    type: "PRODUCT_SCHEMA_QUALITY",
                    page_type: "product",
                    automation_level: "manual_only",
                    value_summary: "Review Product/Offer JSON-LD against visible product data before publishing.",
                  }),
                ],
                items_truncated: true,
                proposed_action_ids: [],
                reviewable_action_ids: [],
                proposed_action_ids_truncated: false,
                action_type_counts: { PRODUCT_SCHEMA_QUALITY: 516 },
                reviewable_action_type_counts: {},
              },
            ],
            total: 516,
            group_count: 1,
            status_counts: { ALL: 516, PROPOSED: 516, APPROVED: 0, REJECTED: 0, APPLIED: 0 },
          },
          error: null,
          status: 200,
        }
      }

      if (path.endsWith("/actions/prioritized") && params?.action_type === "PRODUCT_SCHEMA_QUALITY") {
        return {
          data: {
            items: [
              makeAction("schema-1", {
                type: "PRODUCT_SCHEMA_QUALITY",
                page_type: "product",
                automation_level: "manual_only",
                value_summary: "Review Product/Offer JSON-LD against visible product data before publishing.",
              }),
            ],
            total: 516,
            status_counts: { ALL: 516, PROPOSED: 516, APPROVED: 0, REJECTED: 0, APPLIED: 0 },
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

    render(<DashboardActionsTab projectId="project-1" refreshTrigger={0} />)

    expect(await screen.findByText("Product Schema review")).toBeInTheDocument()
    expect(screen.getByText("Read-only")).toBeInTheDocument()
    expect(screen.getByText("Nothing published")).toBeInTheDocument()
    expect(screen.getAllByText("516").length).toBeGreaterThan(0)
    expect(screen.getByText("Offer.price - 516")).toBeInTheDocument()
    expect(screen.getByText("AggregateRating - 516")).toBeInTheDocument()

    await user.click(screen.getByRole("button", { name: "Show Product Schema previews" }))

    await waitFor(() => {
      expect(fetchJSONMock).toHaveBeenCalledWith(
        "/projects/project-1/actions/prioritized",
        expect.objectContaining({
          action_type: "PRODUCT_SCHEMA_QUALITY",
          limit: 50,
          offset: 0,
          status: "ALL",
        }),
      )
    })

    expect(await screen.findByText(/Product Schema only/i)).toBeInTheDocument()
    expect(screen.getByRole("button", { name: "Show all recommendations" })).toBeInTheDocument()
  })
})
