export type ActionStatus = "PROPOSED" | "APPROVED" | "REJECTED" | "APPLIED"

export type WritePolicyMode = "auto_safe" | "companion_enhanced" | "manual_review"
export type RecommendationConfidence = "HIGH" | "MEDIUM" | "LOW"
export type PageType = "product" | "category" | "article" | "guide" | "support" | "landing" | "utility" | "other"
export type TitleChangeClass = "cleanup_only" | "compression" | "semantic_enrichment" | "query_alignment" | "llm_assisted"
export type BusinessOutcome =
  | "crawl_indexing"
  | "seo_clicks"
  | "product_category_growth"
  | "image_accessibility"
  | "ai_citation_readiness"
  | "internal_linking"
  | "structured_data_quality"
  | "template_impact"
export type AutomationLevel = "auto_publish_safe" | "needs_review" | "manual_only"
export type ConfidenceLevel = "DIAGNOSTIC" | "REVIEW_READY" | "AUTO_DRAFT" | "AUTO_PUBLISH_ELIGIBLE"
export type BusinessRiskLevel = "low" | "medium" | "high"
export type PrioritizedActionGroupBy = "type" | "business_outcome" | "template"
export type PrioritizedActionSortField = "priority_score" | "business_value_score" | "updated_at" | "clicks"
export type PrioritizedActionSortDir = "asc" | "desc"
export type PrioritizedActionScanScope = "latest_completed" | "all_current"
export type RecommendationReadinessBucket =
  | "ALL"
  | "NEEDS_APPROVAL"
  | "CAN_PUBLISH"
  | "NEEDS_SETUP"
  | "MANUAL_WORK"
  | "SAFETY_CHECKS"
  | "DONE"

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

export type SearchConsoleStatus =
  | "not_connected"
  | "connected_not_synced"
  | "synced_no_page_data"
  | "synced_with_data"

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
  candidate_score?: number
  generation_mode?: string
  generation_source?: string
  manual_only?: boolean
  support_mode?: "manual_only" | "auto_supported"
  count?: number
  display_count?: number
  summary?: string
  items?: ActionAltTextItem[]
  faq_candidates?: ActionFaqCandidate[]
  jsonld?: Record<string, unknown>
  visible_product_signals?: string[]
  missing_schema_fields?: string[]
  jsonld_types?: string[]
  schema_preview?: {
    jsonld?: Record<string, unknown>
    publishable?: boolean
    preview_only?: boolean
    blockers?: string[]
    review_state?: string
    included_fields?: string[]
    excluded_fields?: Array<{ field?: string; reason?: string }>
    source?: string
  }
}

export interface ActionQualityGate {
  visible?: boolean
  suppression_reason?: string | null
  snapshot_reliable?: boolean
  snapshot_score?: number
  snapshot_reasons?: string
  page_type_reliable?: boolean
  payload_safe?: boolean
  publish_eligible?: boolean
  llm_validated?: boolean
}

export interface BusinessContext {
  version?: string
  channel?: "seo" | "geo" | "seo_geo" | "technical" | "commerce"
  outcome?: BusinessOutcome
  category?: string
  grouping_scope?: "url" | "template" | "site" | "query_cluster" | "page_cluster"
  template_fingerprint?: string
  template_group_key?: string
  business_fingerprint?: string
  title?: string
  user_problem?: string
  business_reason?: string
  evidence?: Record<string, unknown>
  impact?: {
    score_0_100?: number
    confidence?: "low" | "medium" | "high"
    qualitative_label?: "low" | "medium" | "high"
    estimated_click_uplift_month?: number
    kpi?: string
  }
  action_plan?: {
    action_type?: string
    proposed_change_summary?: string
    automation_level?: AutomationLevel
  }
  safety?: {
    snapshot_reliable?: boolean
    page_type_reliable?: boolean
    content_visible_match?: boolean
    cms_publish_eligible?: boolean
    risk_level?: BusinessRiskLevel
    blockers?: string[]
  }
  baseline?: Record<string, unknown>
  follow_up?: {
    validation_method?: string
    metric_to_monitor?: string
    expected_delay_days?: number | null
  }
  no_gsc_mode?: boolean
}

export interface DashboardAction {
  id: string
  page_id: string
  url: string
  cms_resource_type?: string
  type: string
  status: ActionStatus
  priority_score: number
  business_value_score?: number
  business_context?: BusinessContext
  business_fingerprint?: string
  template_fingerprint?: string
  template_group_key?: string
  confidence_level?: ConfidenceLevel
  confidence_reason?: string
  measurement_status?: "pending" | "validated" | "neutral" | "regressed" | "inconclusive"
  measurement_verdict?: "pending" | "validated" | "neutral" | "regressed" | "inconclusive"
  automation_level?: AutomationLevel
  risk_level?: BusinessRiskLevel
  gsc_metrics?: ActionGscMetrics
  search_console_status?: SearchConsoleStatus
  search_console_message?: string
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
  stale_engine?: boolean
  source_job_id?: string
  source_job_completed_at?: string
  source_scan_kind?: string
  source_audit_history_id?: string
  superseded_by_job_id?: string
  superseded_at?: string
  geo_score_context?: GeoScoreContext
  payload?: ActionPayload
  quality_gate?: ActionQualityGate
  snapshot_reliable?: boolean
  payload_safe?: boolean
  publish_eligible?: boolean
  write_policy?: WritePolicy
  execution_readiness?: {
    bucket?: RecommendationReadinessBucket
    label?: string
    detail?: string
    next_step?: string
    reason_codes?: string[]
    reviewable?: boolean
    ready_to_publish?: boolean
    needs_setup?: boolean
    manual_work?: boolean
    safety_blocked?: boolean
    measurement_ready?: boolean
  }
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
  readiness?: RecommendationReadinessBucket
  scan_scope?: PrioritizedActionScanScope
  listing_context?: {
    latest_completed_job_id?: string | null
    latest_completed_job_finished_at?: string | null
    scan_scope?: PrioritizedActionScanScope
  }
}

export interface PrioritizedActionGroup {
  type: string
  group_by?: PrioritizedActionGroupBy
  group_label?: string | null
  group_label_source?: string | null
  debug_group_key?: string | null
  total: number
  proposed_count: number
  reviewable_count?: number
  items: DashboardAction[]
  items_truncated?: boolean
  proposed_action_ids: string[]
  reviewable_action_ids?: string[]
  proposed_action_ids_truncated?: boolean
  action_type_counts?: Record<string, number>
  reviewable_action_type_counts?: Record<string, number>
}

export interface PrioritizedActionGroupsResponse {
  groups: PrioritizedActionGroup[]
  total?: number
  group_count?: number
  items_per_group?: number
  status_counts?: Record<string, number>
  sorted_by?: PrioritizedActionSortField
  sort_dir?: PrioritizedActionSortDir
  search?: string | null
  readiness?: RecommendationReadinessBucket
  scan_scope?: PrioritizedActionScanScope
  listing_context?: {
    latest_completed_job_id?: string | null
    latest_completed_job_finished_at?: string | null
    scan_scope?: PrioritizedActionScanScope
  }
}
