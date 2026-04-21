export type ActionStatus = "PROPOSED" | "APPROVED" | "REJECTED" | "APPLIED"

export type WritePolicyMode = "auto_safe" | "companion_enhanced" | "manual_review"
export type RecommendationConfidence = "HIGH" | "MEDIUM" | "LOW"
export type PageType = "product" | "category" | "article" | "guide" | "support" | "landing" | "utility" | "other"
export type TitleChangeClass = "cleanup_only" | "compression" | "semantic_enrichment" | "query_alignment" | "llm_assisted"
export type PrioritizedActionSortField = "priority_score" | "updated_at" | "clicks"
export type PrioritizedActionSortDir = "asc" | "desc"
export type PrioritizedActionScanScope = "latest_completed" | "all_current"

export interface WritePolicy {
  mode?: WritePolicyMode
  write_target?: string
  safe?: boolean
  warning?: string | null
  provider?: string | null
  applies_to_visible_content?: boolean
  companion_recommended?: boolean
}

export interface ActionGscMetrics {
  clicks?: number
  impressions?: number
  position?: number
}

export interface GeoScoreContext {
  score_key: string
  score_value: number
  threshold: number
  geo_total: number
}

export interface ActionAltTextItem {
  img_src?: string | null
  link_href?: string | null
  anchor_text?: string | null
  context_text?: string | null
  img_alt?: string | null
  suggested_alt?: string | null
  image_index?: number
}

export interface ActionFaqCandidate {
  question?: string
  answer?: string
  evidence_excerpt?: string
}

export interface ActionPayload {
  current?: string
  proposed?: string
  manual_only?: boolean
  support_mode?: "manual_only" | "auto_supported"
  count?: number
  display_count?: number
  summary?: string
  items?: ActionAltTextItem[]
  faq_candidates?: ActionFaqCandidate[]
  jsonld?: Record<string, unknown>
}

export interface DashboardAction {
  id: string
  page_id: string
  url: string
  cms_resource_type?: string
  type: string
  status: ActionStatus
  priority_score: number
  gsc_metrics?: ActionGscMetrics
  updated_at: string
  created_at: string
  rationale?: string
  source?: string
  page_type?: PageType
  page_type_source?: string
  page_type_confirmed?: boolean
  problem_summary?: string
  value_summary?: string
  field_modified?: string
  recommendation_confidence?: RecommendationConfidence
  title_change_class?: TitleChangeClass
  title_strategy?: string
  title_value_score?: number
  entity_coverage_gain?: number
  engine_version?: string
  needs_reaudit?: boolean
  source_job_id?: string
  source_job_completed_at?: string
  source_scan_kind?: string
  source_audit_history_id?: string
  superseded_by_job_id?: string
  superseded_at?: string
  geo_score_context?: GeoScoreContext
  payload?: ActionPayload
  write_policy?: WritePolicy
}

export interface PrioritizedActionsResponse {
  items: DashboardAction[]
  total?: number
  limit?: number
  offset?: number
  status_counts?: Record<string, number>
  sorted_by?: PrioritizedActionSortField
  sort_dir?: PrioritizedActionSortDir
  search?: string | null
  scan_scope?: PrioritizedActionScanScope
  listing_context?: {
    latest_completed_job_id?: string | null
    latest_completed_job_finished_at?: string | null
    scan_scope?: PrioritizedActionScanScope
  }
}
