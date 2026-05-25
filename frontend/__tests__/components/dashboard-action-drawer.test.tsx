import { render, screen } from "@testing-library/react"
import userEvent from "@testing-library/user-event"
import { describe, expect, it, vi } from "vitest"
import { DashboardActionDrawer } from "@/components/dashboard-action-drawer"
import type { DashboardAction } from "@/lib/action-types"

vi.mock("@/lib/audit-api", () => ({
  getAuditHistoryById: vi.fn(),
  getPageAuditHistory: vi.fn().mockResolvedValue({ items: [], series: [] }),
}))

function makeAction(overrides: Partial<DashboardAction> = {}): DashboardAction {
  return {
    id: "action-1",
    page_id: "page-1",
    url: "https://example.com/product",
    type: "UPDATE_META_DESCRIPTION",
    status: "PROPOSED",
    priority_score: 82,
    updated_at: "2026-04-18T00:00:00Z",
    created_at: "2026-04-18T00:00:00Z",
    payload: {
      current: "",
      proposed: "A clear buyer-facing meta description for this page.",
    },
    ...overrides,
  }
}

describe("DashboardActionDrawer", () => {
  it("does not offer approval for manual tasks", async () => {
    const user = userEvent.setup()
    const onApprove = vi.fn()
    const onReject = vi.fn()

    render(
      <DashboardActionDrawer
        action={makeAction({
          type: "ADD_TLDR_SUMMARY",
          execution_readiness: {
            bucket: "MANUAL_WORK",
            label: "Manual task",
            detail: "This recommendation is useful, but it is not part of the controlled publish workflow yet.",
            next_step: "Review manually",
            reason_codes: ["manual_work_required"],
            reviewable: true,
            ready_to_publish: false,
            manual_work: true,
          },
        })}
        isOpen
        onClose={vi.fn()}
        onApprove={onApprove}
        onReject={onReject}
      />,
    )

    expect(screen.getByText("Work queue")).toBeInTheDocument()
    expect(screen.getAllByText("Manual task").length).toBeGreaterThan(0)
    expect(screen.queryByText("TO REVIEW")).not.toBeInTheDocument()
    expect(screen.queryByRole("button", { name: /approve/i })).not.toBeInTheDocument()

    await user.click(screen.getByRole("button", { name: /dismiss recommendation/i }))
    expect(onApprove).not.toHaveBeenCalled()
    expect(onReject).toHaveBeenCalledWith("action-1")
  })

  it("labels safety-held drafts by their work queue instead of To Review", () => {
    render(
      <DashboardActionDrawer
        action={makeAction({
          execution_readiness: {
            bucket: "SAFETY_CHECKS",
            label: "Needs better draft",
            detail: "The meta description is too generic for a safe publish test.",
            next_step: "Improve meta description",
            reason_codes: ["meta_description_generic"],
            reviewable: false,
            ready_to_publish: false,
            safety_blocked: true,
          },
        })}
        isOpen
        onClose={vi.fn()}
        onApprove={vi.fn()}
        onReject={vi.fn()}
      />,
    )

    expect(screen.getAllByText("Needs better draft").length).toBeGreaterThan(0)
    expect(screen.queryByText("TO REVIEW")).not.toBeInTheDocument()
    expect(screen.queryByRole("button", { name: /approve/i })).not.toBeInTheDocument()
  })

  it("offers approval only for recommendations that need review", () => {
    render(
      <DashboardActionDrawer
        action={makeAction({
          page_type: "product",
          payload: {
            current: "",
            proposed: "A clear buyer-facing meta description for this page.",
            candidate_score: 0.94,
          },
          execution_readiness: {
            bucket: "NEEDS_APPROVAL",
            label: "Needs review",
            detail: "Review the recommendation before it can enter the publish workflow.",
            next_step: "Approve if correct",
            reason_codes: [],
            reviewable: true,
            ready_to_publish: false,
          },
        })}
        isOpen
        onClose={vi.fn()}
        onApprove={vi.fn()}
        onReject={vi.fn()}
      />,
    )

    expect(screen.getByRole("button", { name: /approve for final preview/i })).toBeInTheDocument()
    expect(screen.getByRole("button", { name: /^reject$/i })).toBeInTheDocument()
    expect(screen.getByText("Draft quality 94%")).toBeInTheDocument()
  })

  it("lets users remove an approval before publishing", async () => {
    const user = userEvent.setup()
    const onReopen = vi.fn()

    render(
      <DashboardActionDrawer
        action={makeAction({
          status: "APPROVED",
          execution_readiness: {
            bucket: "CAN_PUBLISH",
            label: "Ready for Publish",
            detail: "Approved and eligible for a final preview before publishing.",
            next_step: "Preview in Publish",
            reason_codes: [],
            reviewable: false,
            ready_to_publish: true,
          },
          write_policy: {
            mode: "companion_enhanced",
            write_target: "companion_seo_meta_description",
            safe: true,
            provider: "wordpress",
          },
        })}
        isOpen
        onClose={vi.fn()}
        onApprove={vi.fn()}
        onReject={vi.fn()}
        onReopen={onReopen}
      />,
    )

    expect(screen.getByText(/applies to: meta description/i)).toBeInTheDocument()
    expect(screen.queryByText(/companion seo/i)).not.toBeInTheDocument()
    await user.click(screen.getByRole("button", { name: /remove approval/i }))
    expect(onReopen).toHaveBeenCalledWith("action-1")
  })

  it("uses product wording for AI visibility signals", () => {
    render(
      <DashboardActionDrawer
        action={makeAction({
          source: "geo_analyzer",
          geo_score_context: {
            score_key: "citation_readiness_score",
            score_value: 0.17,
            threshold: 0.4,
            geo_total: 42,
          },
        })}
        isOpen
        onClose={vi.fn()}
      />,
    )

    expect(screen.getByText("AI visibility context")).toBeInTheDocument()
    expect(screen.getByText("Citation readiness")).toBeInTheDocument()
    expect(screen.queryByText("citation_readiness_score")).not.toBeInTheDocument()
  })
})
