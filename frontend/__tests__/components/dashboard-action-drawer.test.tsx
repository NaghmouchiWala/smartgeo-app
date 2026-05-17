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

  it("renders Product Schema preview as manual review only", async () => {
    getPageAuditHistoryMock.mockResolvedValue({
      page_id: "page-schema",
      limit: 3,
      items: [],
      series: [],
    })

    render(
      <DashboardActionDrawer
        action={{
          id: "schema-action",
          page_id: "",
          url: "https://example.com/product",
          type: "PRODUCT_SCHEMA_QUALITY",
          status: "PROPOSED",
          priority_score: 60,
          updated_at: "2026-05-15T00:00:00Z",
          created_at: "2026-05-15T00:00:00Z",
          automation_level: "manual_only",
          field_modified: "manual_recommendation",
          write_policy: {
            mode: "manual_review",
            write_target: "manual_only",
            safe: false,
            warning: "This CMS write path is not explicitly classified yet. Review manually until a safe target is implemented.",
          },
          payload: {
            manual_only: true,
            summary: "Review Product/Offer JSON-LD against visible product data before publishing.",
            missing_schema_fields: ["Offer.price", "Offer.priceCurrency"],
            schema_preview: {
              preview_only: true,
              publishable: false,
              review_state: "ready_for_schema_review",
              included_fields: ["Product.name", "Offer.price", "Offer.priceCurrency"],
              excluded_fields: [
                { field: "AggregateRating", reason: "Ratings are never inferred without trusted review data." },
              ],
              jsonld: {
                "@context": "https://schema.org",
                "@type": "Product",
                name: "Example product",
                offers: {
                  "@type": "Offer",
                  price: "29",
                  priceCurrency: "TND",
                  availability: "https://schema.org/InStock",
                },
              },
            },
          },
        }}
        isOpen={true}
        onClose={() => {}}
      />,
    )

    expect(screen.getByText("Product Schema Review")).toBeInTheDocument()
    expect(screen.getByText("Preview only")).toBeInTheDocument()
    expect(screen.getByText("Ready for schema review")).toBeInTheDocument()
    expect(screen.getByText("Area: Manual review")).toBeInTheDocument()
    expect(screen.getByText("Publishing target: Manual review")).toBeInTheDocument()
    expect(screen.getByText("Publishing is disabled for this recommendation until a supported safe publishing target is available.")).toBeInTheDocument()
    expect(screen.getByText("Included in preview")).toBeInTheDocument()
    expect(screen.getByText("Offer.price")).toBeInTheDocument()
    expect(screen.getByText("Not included without stronger evidence")).toBeInTheDocument()
    expect(screen.getByText("AggregateRating")).toBeInTheDocument()
    expect(screen.getByText("29")).toBeInTheDocument()
    expect(screen.getByText("TND")).toBeInTheDocument()
    expect(screen.getByText("InStock")).toBeInTheDocument()
    expect(screen.getByText(/Nothing is published from this preview/i)).toBeInTheDocument()
    expect(screen.queryByText(/manual_only|manual_recommendation|CMS write path/i)).not.toBeInTheDocument()
  })
})
