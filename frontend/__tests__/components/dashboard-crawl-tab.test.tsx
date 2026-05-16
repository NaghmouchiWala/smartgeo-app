import { render, screen, waitFor } from "@testing-library/react"
import { beforeEach, describe, expect, it, vi } from "vitest"
import { DashboardCrawlTab } from "@/components/dashboard-crawl-tab"

const listCrawlJobsMock = vi.fn()
const getRenderCoverageReportMock = vi.fn()
const fetchJSONMock = vi.fn()

vi.mock("@/lib/crawl-api", () => ({
  createCrawlJob: vi.fn(),
  getRenderCoverageReport: (...args: unknown[]) => getRenderCoverageReportMock(...args),
  listCrawlJobs: (...args: unknown[]) => listCrawlJobsMock(...args),
}))

vi.mock("@/lib/api-client", () => ({
  fetchJSON: (...args: unknown[]) => fetchJSONMock(...args),
}))

vi.mock("@/hooks/use-toast", () => ({
  useToast: () => ({ toast: vi.fn() }),
}))

describe("DashboardCrawlTab", () => {
  beforeEach(() => {
    listCrawlJobsMock.mockReset()
    getRenderCoverageReportMock.mockReset()
    fetchJSONMock.mockReset()
  })

  it("explains non-JavaScript crawl failures without exposing raw reason codes", async () => {
    listCrawlJobsMock.mockResolvedValue({
      data: [
        {
          id: "job-current",
          project_id: "project-1",
          status: "DONE",
          strategy: "HYBRID",
          config: { discovery_mode: "HYBRID", max_urls_total: 500 },
          stats: {
            pages_loaded: 300,
            failed: 12,
            actions_created: 50,
            sitemap_audited: 200,
            crawl_audited: 100,
            both_sources_audited: 0,
            audits_done: 300,
            sitemap_noise_rejected: 20,
            render_attempted: 10,
            render_succeeded: 10,
            render_required: 0,
            render_budget_exhausted: 0,
            unreliable_snapshots: 2,
            error_snapshots: 0,
          },
          created_at: "2026-05-16T00:00:00Z",
          updated_at: "2026-05-16T00:10:00Z",
          started_at: "2026-05-16T00:00:00Z",
          finished_at: "2026-05-16T00:10:00Z",
        },
      ],
      error: null,
      status: 200,
    })
    fetchJSONMock.mockResolvedValue({
      data: { total: 50, quality_counts: { suppressed: { total: 0, by_reason: {} } } },
      error: null,
      status: 200,
    })
    getRenderCoverageReportMock.mockResolvedValue({
      data: {
        project_id: "project-1",
        job_id: "job-current",
        status: "DONE",
        summary: {
          attempted: 10,
          succeeded: 10,
          still_needs_render: 0,
          capacity_busy: 0,
          success_rate: 1,
          priority: { high: 5, normal: 5, low: 0 },
        },
        by_priority: {
          high: {
            priority: "high",
            total_urls: 5,
            render_attempted: 5,
            recovered_by_browser: 5,
            still_needs_browser: 0,
            capacity_busy: 0,
            loaded_without_browser: 0,
            unreliable_after_browser: 0,
            not_loaded_for_other_reasons: 12,
          },
          normal: {
            priority: "normal",
            total_urls: 5,
            render_attempted: 5,
            recovered_by_browser: 5,
            still_needs_browser: 0,
            capacity_busy: 0,
            loaded_without_browser: 0,
            unreliable_after_browser: 0,
            not_loaded_for_other_reasons: 0,
          },
          low: {
            priority: "low",
            total_urls: 0,
            render_attempted: 0,
            recovered_by_browser: 0,
            still_needs_browser: 0,
            capacity_busy: 0,
            loaded_without_browser: 0,
            unreliable_after_browser: 0,
            not_loaded_for_other_reasons: 0,
          },
        },
        by_page_type: {},
        non_render_failures: {
          total: 12,
          summary: "12 pages failed for reasons outside JavaScript loading.",
          top_reasons: [
            { code: "server_or_page_error", label: "Server or page error", count: 8 },
            { code: "blocked_by_crawl_rules", label: "Blocked by crawl rules", count: 4 },
          ],
        },
        metadata: {
          per_url_render_outcomes_known: 10,
          expected_render_attempts_from_job_stats: 10,
          per_url_render_outcomes_complete: true,
        },
        acceptance: {
          status: "ready",
          ready_for_bloc_b_qa: true,
          high_priority_problem_count: 0,
          notes: [],
        },
      },
      error: null,
      status: 200,
    })

    render(<DashboardCrawlTab projectId="project-1" />)

    await waitFor(() => {
      expect(screen.getByText("Pages not loaded")).toBeInTheDocument()
    })

    expect(screen.getByText("12 pages failed for reasons outside JavaScript loading.")).toBeInTheDocument()
    expect(screen.getByText("Server or page error")).toBeInTheDocument()
    expect(screen.getByText("Blocked by crawl rules")).toBeInTheDocument()
    expect(screen.queryByText(/server_or_page_error/i)).not.toBeInTheDocument()
    expect(screen.queryByText(/blocked_by_crawl_rules/i)).not.toBeInTheDocument()
  })
})
