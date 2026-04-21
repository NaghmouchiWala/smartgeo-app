export interface AuditSeverityCount {
  severity: string
  count: number
}

export interface AuditIssueDetail {
  id: string
  type: string
  severity: string
  affected_pages: number
  description: string
}

export interface AuditIndexabilitySummary {
  blocked: number
  at_risk: number
  indexable: number
}

export interface AuditSummary {
  audit_score: number
  issues_by_severity: AuditSeverityCount[]
  issue_details: AuditIssueDetail[]
  indexability_summary?: AuditIndexabilitySummary
  action_candidates_total?: number
  action_surfaced_total?: number
  action_suppressed_total?: number
  action_filtered_by_config_total?: number
  action_filtered_by_payload_total?: number
}

export interface AuditHistorySeriesItem {
  created_at: string
  score: number
  score_delta_from_previous: number | null
  issues_count: number
  actions_count: number
}

export interface AuditHistoryItem {
  id: string
  page_id?: string
  score?: number
  issues?: unknown[]
  actions?: unknown[]
  created_at: string
  score_delta_from_previous?: number | null
  issues_delta_from_previous?: number | null
  actions_delta_from_previous?: number | null
}

export interface AuditHistoryResponse {
  items: AuditHistoryItem[]
  page_id: string
  limit: number
  series?: AuditHistorySeriesItem[]
}
