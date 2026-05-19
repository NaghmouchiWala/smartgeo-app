import { fetchJSON } from "./api-client"
import type { DryRunResult } from "./executions-api"

export interface ApplyV0Candidate {
  action_id: string
  action_hash: string
  action_type: string
  action_label: string
  page_type: string
  page_hash: string
  business_outcome: string
  family: string
  measurement_state: string
  measurement_label: string
  write_policy?: {
    safe?: boolean
    mode?: string
    write_target?: string
    applies_to_visible_content?: boolean
    companion_recommended?: boolean
  }
  cms_mapping?: {
    present?: boolean
    resource_type?: string
  }
  priority_score: number
  business_value_score: number
  dry_run_required: boolean
  dry_run_available_now: boolean
  manual_approval_required: boolean
  approval_required_before_dry_run: boolean
  approval_state: string
  next_step: string
  batch_limit_recommended: number
}

export interface ApplyV0DistributionItem {
  key: string
  label: string
  count: number
}

export interface ApplyV0Report {
  project_id: string
  scan_scope: string
  latest_completed_job_id?: string | null
  read_only: boolean
  cms: {
    connected: boolean
    type?: string | null
  }
  gsc: {
    connected: boolean
    synced: boolean
  }
  totals: {
    recommendations_checked: number
    ready_for_review: number
    approved_for_dry_run: number
    ready_for_dry_run: number
    first_batch_count: number
    excluded: number
  }
  distribution: {
    ready_by_action_type: ApplyV0DistributionItem[]
    measurement_states: ApplyV0DistributionItem[]
    approval_states: ApplyV0DistributionItem[]
    excluded_reasons: ApplyV0DistributionItem[]
    excluded_by_action_type: Array<{
      key: string
      label?: string
      reason: string
      reason_label?: string
      count: number
    }>
  }
  first_batch: ApplyV0Candidate[]
  guardrails: string[]
}

export interface ApplyV0ApprovalResult {
  action_id: string
  status: string
  approval_id?: string
  reason?: string
  dry_run_only?: boolean
}

export interface ApplyV0ApprovalResponse {
  project_id: string
  approved: number
  skipped: number
  max_batch: number
  results: ApplyV0ApprovalResult[]
  guardrails: string[]
}

export async function getApplyV0Candidates(projectId: string, limit = 5): Promise<ApplyV0Report> {
  const res = await fetchJSON<ApplyV0Report>(`/projects/${projectId}/observability/apply-v0-candidates`, {
    limit,
  })
  if (res.error) throw new Error(res.error)
  if (!res.data) throw new Error("No controlled publish test data returned")
  return res.data
}

export async function approveApplyV0DryRun(
  projectId: string,
  actionIds: string[],
): Promise<ApplyV0ApprovalResponse> {
  const res = await fetchJSON<ApplyV0ApprovalResponse>(
    `/projects/${projectId}/executions/apply-v0/approve-dry-run`,
    undefined,
    {
      method: "POST",
      body: { action_ids: actionIds },
    },
  )
  if (res.error) throw new Error(res.error)
  if (!res.data) throw new Error("No dry-run approval response returned")
  return res.data
}

export async function dryRunApplyV0(
  projectId: string,
  actionIds: string[],
): Promise<{ results: DryRunResult[]; guardrails?: string[] }> {
  const res = await fetchJSON<{ results: DryRunResult[]; guardrails?: string[] }>(
    `/projects/${projectId}/executions/apply-v0/dry-run`,
    undefined,
    {
      method: "POST",
      body: { action_ids: actionIds },
    },
  )
  if (res.error) throw new Error(res.error)
  return res.data || { results: [] }
}
