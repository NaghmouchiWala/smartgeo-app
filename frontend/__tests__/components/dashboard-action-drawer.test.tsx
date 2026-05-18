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

    expect(screen.getByText("Product details check")).toBeInTheDocument()
    expect(screen.getByText("Improve product details for search")).toBeInTheDocument()
    expect(screen.getByText("Review only")).toBeInTheDocument()
    expect(screen.getByText("Ready to review")).toBeInTheDocument()
    expect(screen.getByText("Review the product details against what shoppers can see on the page before publishing.")).toBeInTheDocument()
    expect(screen.getByText("Area: Manual review")).toBeInTheDocument()
    expect(screen.getByText("Applies to: Manual review")).toBeInTheDocument()
    expect(screen.getByText("This recommendation needs a supported publishing path before it can be applied safely.")).toBeInTheDocument()
    expect(screen.getByText("Used in this check")).toBeInTheDocument()
    expect(screen.getAllByText("Price").length).toBeGreaterThan(0)
    expect(screen.getByText("Left out until verified")).toBeInTheDocument()
    expect(screen.getByText("Ratings")).toBeInTheDocument()
    expect(screen.getByText(/trusted review data/)).toBeInTheDocument()
    expect(screen.getByText("29")).toBeInTheDocument()
    expect(screen.getByText("TND")).toBeInTheDocument()
    expect(screen.getByText("InStock")).toBeInTheDocument()
    expect(screen.getByText("Search markup preview")).toBeInTheDocument()
    expect(screen.getByText(/Nothing is changed from this screen/i)).toBeInTheDocument()
    expect(screen.queryByText("Product Schema Review")).not.toBeInTheDocument()
    expect(screen.queryByText("Improve product schema")).not.toBeInTheDocument()
    expect(screen.queryByText("Preview only")).not.toBeInTheDocument()
    expect(screen.queryByText("Ready for schema review")).not.toBeInTheDocument()
    expect(screen.queryByText("Publishing target: Manual review")).not.toBeInTheDocument()
    expect(screen.queryByText(/manual_only|manual_recommendation|CMS write path/i)).not.toBeInTheDocument()
  })
})
