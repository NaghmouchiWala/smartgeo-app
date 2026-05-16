// ── Crawl Job Types ──────────────────────────────────────────────

export type CrawlStrategy = "HYBRID" | "SITEMAP_ONLY"
export type DiscoveryMode = "HYBRID" | "REAL_CRAWL_FIRST"

export type JobStatus = "QUEUED" | "RUNNING" | "DONE" | "FAILED" | "CANCELLED"

export interface ParamsPolicy {
  mode: "allowlist"
  allow_params: string[]
  pagination_max: number
}

export interface CreateCrawlJobPayload {
  strategy: CrawlStrategy
  discovery_mode: DiscoveryMode
  max_urls_total: number | null
  max_depth: number
  concurrency: number | null
  allow_subdomains: boolean
  respect_robots: boolean
  sitemap_only: boolean
  crawl_discovery_budget_ratio: number | null
  mobile: boolean
  params_policy: ParamsPolicy
}

export interface CrawlJobStats {
  discovered_total?: number
  queued_total?: number
  fetched_ok?: number
  pages_loaded?: number
  failed?: number
  skipped?: number
  extracted_done?: number
  audits_done?: number
  actions_created?: number
  action_candidates_total?: number
  action_surfaced_total?: number
  action_suppressed_total?: number
  action_suppressed_by_gate_total?: number
  action_filtered_by_config_total?: number
  action_filtered_by_payload_total?: number
  action_suppressed_reasons?: Record<string, number>
  sitemap_discovered?: number
  crawl_discovered?: number
  sitemap_queued?: number
  crawl_queued?: number
  sitemap_audited?: number
  crawl_audited?: number
  both_sources_audited?: number
  sitemap_noise_rejected?: number
  unreliable_snapshots?: number
  error_snapshots?: number
  missing_from_sitemap_count?: number
  not_crawlable_from_sitemap_count?: number
  noise_ratio?: number
  consecutive_fail?: number
  pending_collector_count?: number
  needs_collector?: boolean
  collector_fetched?: number
  render_attempted?: number
  render_succeeded?: number
  render_required?: number
  render_budget_exhausted?: number
  render_priority_high?: number
  render_priority_normal?: number
  render_priority_low?: number
}

export interface CrawlJobConfig {
  strategy?: CrawlStrategy
  discovery_mode?: DiscoveryMode
  max_urls_total?: number | null
  max_depth?: number
  concurrency?: number | null
  allow_subdomains?: boolean
  respect_robots?: boolean
  sitemap_only?: boolean
  crawl_discovery_budget_ratio?: number | null
  mobile?: boolean
  params_policy?: ParamsPolicy
  [key: string]: unknown
}

export interface CrawlJob {
  id: string
  project_id: string
  status: JobStatus
  strategy: CrawlStrategy
  config: CrawlJobConfig
  stats: CrawlJobStats
  created_at: string
  updated_at: string
  started_at: string | null
  finished_at: string | null
  not_before_at?: string | null
  cancel_requested_at?: string | null
  failure_reason?: string | null
}

export interface CancelJobResponse {
  job_id: string
  status: JobStatus
  cancel_requested_at: string
}

// ── URL types ────────────────────────────────────────────────────

export interface RenderCoverageCounts {
  total_urls: number
  render_attempted: number
  recovered_by_browser: number
  still_needs_browser: number
  capacity_busy: number
  loaded_without_browser: number
  unreliable_after_browser: number
  not_loaded_for_other_reasons: number
}

export interface RenderCoverageBucket extends RenderCoverageCounts {
  priority: "high" | "normal" | "low"
}

export interface RenderCoveragePageTypeBucket extends RenderCoverageCounts {
  page_type: string
}

export interface NonRenderFailureReason {
  code: string
  label: string
  count: number
}

export interface RenderCoverageReport {
  project_id: string
  job_id: string | null
  status: string | null
  created_at?: string | null
  finished_at?: string | null
  summary: {
    attempted: number
    succeeded: number
    still_needs_render: number
    capacity_busy: number
    success_rate: number | null
    priority: {
      high: number
      normal: number
      low: number
    }
  }
  by_priority: {
    high: RenderCoverageBucket
    normal: RenderCoverageBucket
    low: RenderCoverageBucket
  }
  by_page_type: Record<string, RenderCoveragePageTypeBucket>
  non_render_failures?: {
    total: number
    summary: string
    top_reasons: NonRenderFailureReason[]
  }
  metadata: {
    per_url_render_outcomes_known: number
    expected_render_attempts_from_job_stats: number
    per_url_render_outcomes_complete: boolean
  }
  acceptance: {
    status: string
    ready_for_bloc_b_qa: boolean
    high_priority_problem_count?: number
    notes: string[]
  }
}

export type UrlState =
  | "PENDING"
  | "FETCHING"
  | "FETCHED"
  | "EXTRACTED"
  | "AUDITED"
  | "ACTIONED"
  | "FAILED"
  | "SKIPPED"

export type UrlSource = "SITEMAP" | "CRAWL"
export type UrlSourceFilter = "SITEMAP" | "CRAWL" | "SITEMAP_ONLY" | "CRAWL_ONLY" | "BOTH"

export interface CrawlUrlItem {
  url: string
  url_normalized?: string
  url_key: string
  state: UrlState
  sources?: string[]
  depth?: number
  attempts?: number
  priority?: number
  http_status?: number | null
  content_type?: string | null
  status_label?: string | null
  issue_label?: string | null
  issue_detail?: string | null
  updated_at: string
}

export interface CrawlUrlsResponse {
  items: CrawlUrlItem[]
  limit: number
  offset: number
}

// ── Error types ──────────────────────────────────────────────────

export interface CrawlErrorItem {
  url: string
  url_normalized?: string
  url_key: string
  state: "FAILED" | "SKIPPED"
  error_code: string | null
  error_detail: string | null
  status_label?: string | null
  issue_label?: string | null
  issue_detail?: string | null
  updated_at: string
}

export interface CrawlErrorsResponse {
  items: CrawlErrorItem[]
  limit: number
  offset: number
}

// ── Default form values ──────────────────────────────────────────

export const DEFAULT_CRAWL_FORM: CreateCrawlJobPayload = {
  strategy: "HYBRID",
  discovery_mode: "HYBRID",
  max_urls_total: null,
  max_depth: 3,
  concurrency: null,
  allow_subdomains: false,
  respect_robots: true,
  sitemap_only: false,
  crawl_discovery_budget_ratio: null,
  mobile: false,
  params_policy: {
    mode: "allowlist",
    allow_params: ["page", "p", "paged"],
    pagination_max: 10,
  },
}
