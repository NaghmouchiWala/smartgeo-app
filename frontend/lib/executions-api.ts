import { fetchJSON } from "./api-client"

export interface ExecutionResult {
  execution_id?: string
  action_id: string
  status:
    | "APPLIED"
    | "APPLY_FAILED"
    | "ROLLED_BACK"
    | "ROLLBACK_FAILED"
    | "ROLLBACK_CONFLICT"
    | "SCHEDULED"
    | "SKIPPED_UNSUPPORTED"
    | "SKIPPED_NOT_APPROVED"
    | "SKIPPED_ALREADY_CLAIMED"
    | "SKIPPED_IDEMPOTENT"
    | "ERROR"
  error?: string
  diff_preview?: string
  warnings?: string[]
}

export interface DryRunResult {
  action_id: string
  status: "DRY_RUN_OK" | "SKIPPED_UNSUPPORTED" | "SKIPPED_NOT_APPROVED" | "ERROR"
  field?: string
  execution_id?: string
  current_value?: string
  proposed_value?: string
  diff_preview?: string
  warnings?: string[]
  error?: string
  faq_preview?: {
    current_enabled?: boolean
    current_items?: Array<{
      question?: string
      answer?: string
      evidence_excerpt?: string
    }>
    proposed_items?: Array<{
      question?: string
      answer?: string
      evidence_excerpt?: string
    }>
    jsonld?: Record<string, unknown>
  }
}

export interface ImpactEstimate {
  total_actions: number
  pages_affected: number
  estimated_traffic_change_pct: number
  estimated_impressions_change: number
  confidence: "HIGH" | "MEDIUM" | "LOW"
  breakdown: Array<{
    page_id: string
    actions_count: number
    current_impressions: number
    current_position: number | null
    estimated_position_change: number
  }>
}

export interface ExecutionTimelineEvent {
  id: string
  action_id: string
  page_id: string
  url: string
  action_type: string
  cms_resource_type?: string
  status: string
  created_at: string
  updated_at: string
  before_snapshot?: Record<string, unknown>
  after_snapshot?: Record<string, unknown>
  error_detail?: string | null
  warning_detail?: string | null
  reconcile_needed?: boolean
}

export async function dryRunActions(projectId: string, actionIds: string[]): Promise<{ results: DryRunResult[] }> {
  const res = await fetchJSON<{ results: DryRunResult[] }>(
    `/projects/${projectId}/executions/dry-run`,
    undefined,
    {
      method: "POST",
      body: { action_ids: actionIds },
    },
  )
  if (res.error) throw new Error(res.error)
  return res.data || { results: [] }
}

export async function applyActions(projectId: string, actionIds: string[]): Promise<{ results: ExecutionResult[] }> {
  const res = await fetchJSON<{ results: ExecutionResult[] }>(
    `/projects/${projectId}/executions/apply`,
    undefined,
    {
      method: "POST",
      body: { action_ids: actionIds },
    },
  )
  if (res.error) throw new Error(res.error)
  return res.data || { results: [] }
}

export async function scheduleActions(projectId: string, actionIds: string[], scheduledAt: string): Promise<{ results: ExecutionResult[] }> {
  const res = await fetchJSON<{ results: ExecutionResult[] }>(
    `/projects/${projectId}/executions/schedule`,
    undefined,
    {
      method: "POST",
      body: { action_ids: actionIds, scheduled_at: scheduledAt },
    },
  )
  if (res.error) throw new Error(res.error)
  return res.data || { results: [] }
}

export async function estimateImpact(projectId: string, actionIds: string[]): Promise<ImpactEstimate> {
  const res = await fetchJSON<ImpactEstimate>(`/projects/${projectId}/executions/impact-estimate`, {
    action_ids: actionIds.join(","),
  })
  if (res.error) throw new Error(res.error)
  return (
    res.data || {
      total_actions: 0,
      pages_affected: 0,
      estimated_traffic_change_pct: 0,
      estimated_impressions_change: 0,
      confidence: "LOW",
      breakdown: [],
    }
  )
}

export async function rollbackExecution(projectId: string, executionId: string, force = false): Promise<ExecutionResult> {
  const res = await fetchJSON<ExecutionResult>(
    `/projects/${projectId}/executions/${executionId}/rollback`,
    undefined,
    {
      method: "POST",
      body: { force },
    },
  )
  if (res.error) throw new Error(res.error)
  return res.data || { execution_id: executionId, action_id: "", status: "ERROR", error: "No data returned" }
}

export async function cancelScheduledExecution(projectId: string, executionId: string): Promise<ExecutionResult> {
  const res = await fetchJSON<ExecutionResult>(
    `/projects/${projectId}/executions/${executionId}/schedule`,
    undefined,
    {
      method: "DELETE",
    },
  )
  if (res.error) throw new Error(res.error)
  return res.data || { execution_id: executionId, action_id: "", status: "ERROR", error: "No data returned" }
}

export async function getExecutionTimeline(projectId: string, pageId?: string, limit = 50, offset = 0): Promise<{ items: ExecutionTimelineEvent[], total: number }> {
  const path = pageId
    ? `/projects/${projectId}/executions/timeline/${pageId}`
    : `/projects/${projectId}/executions`
  const res = await fetchJSON<{ items: ExecutionTimelineEvent[]; total: number }>(path, { limit, offset })
  if (res.error) throw new Error(res.error)
  return res.data || { items: [], total: 0 }
}
