"use client"

import { useEffect, useMemo, useState } from "react"
import { AlertCircle, CheckCircle2, Eye, ShieldCheck } from "lucide-react"

import {
  AlertDialog,
  AlertDialogAction,
  AlertDialogCancel,
  AlertDialogContent,
  AlertDialogDescription,
  AlertDialogFooter,
  AlertDialogHeader,
  AlertDialogTitle,
} from "@/components/ui/alert-dialog"
import { Badge } from "@/components/ui/badge"
import { Button } from "@/components/ui/button"
import { Card, CardContent, CardDescription, CardHeader, CardTitle } from "@/components/ui/card"
import { Checkbox } from "@/components/ui/checkbox"
import { Skeleton } from "@/components/ui/skeleton"
import {
  applyApplyV0,
  approveApplyV0DryRun,
  dryRunApplyV0,
  getApplyV0Candidates,
  removeApplyV0DryRunApproval,
  type ApplyV0Report,
} from "@/lib/apply-v0-api"
import type { DryRunResult, ExecutionResult } from "@/lib/executions-api"

function formatCount(value: number | undefined) {
  return Number(value || 0).toLocaleString()
}

function friendlyBlockerLabel(label: string, key: string) {
  if (key === "wordpress_setup") return "WordPress setup"
  if (key === "draft_or_target_quality") return "Draft or image target needs work"
  if (key === "safety_or_freshness") return "Safety check or fresh scan needed"
  if (key === "public_verification") return "Live result check needed"
  if (key === "outside_v0_scope") return "Handled outside this first publish test"
  if (key === "not_apply_v0_candidate") return "Saved for later"
  if (key === "write_policy_not_safe") return "Needs a safer publishing path"
  if (key === "cms_mapping_missing") return "Page not matched in CMS"
  if (key === "manual_review_required") return "Needs manual review"
  if (key === "quality_gate_failed") return "Hidden by safety checks"
  if (key === "not_in_review_queue") return "Not waiting for review"
  return label || key.replaceAll("_", " ")
}

function friendlyMeasurementLabel(label: string, key: string) {
  if (key === "no_search_console_data_for_page") return "No Search Console data yet"
  if (key === "measurable") return "Search data available"
  if (key === "search_console_not_connected") return "Search Console not connected"
  if (key === "low_impressions") return "Not enough search data"
  return label || key.replaceAll("_", " ")
}

export function ApplyV0ReadinessCard({
  projectId,
  refreshTrigger = 0,
  onOpenRecommendations,
}: {
  projectId: string
  refreshTrigger?: number
  onOpenRecommendations?: () => void
}) {
  const [report, setReport] = useState<ApplyV0Report | null>(null)
  const [loading, setLoading] = useState(true)
  const [error, setError] = useState<string | null>(null)
  const [selectedIds, setSelectedIds] = useState<string[]>([])
  const [approving, setApproving] = useState(false)
  const [removingApproval, setRemovingApproval] = useState(false)
  const [previewing, setPreviewing] = useState(false)
  const [publishing, setPublishing] = useState(false)
  const [confirmPublishOpen, setConfirmPublishOpen] = useState(false)
  const [actionMessage, setActionMessage] = useState<string | null>(null)
  const [previewResults, setPreviewResults] = useState<DryRunResult[]>([])
  const [publishResults, setPublishResults] = useState<ExecutionResult[]>([])

  useEffect(() => {
    let cancelled = false

    async function load() {
      try {
        setLoading(true)
        setError(null)
        const data = await getApplyV0Candidates(projectId, 5)
        if (!cancelled) setReport(data)
      } catch (err) {
        if (!cancelled) setError(err instanceof Error ? err.message : "Could not load publish readiness")
      } finally {
        if (!cancelled) setLoading(false)
      }
    }

    void load()
    return () => {
      cancelled = true
    }
  }, [projectId, refreshTrigger])

  const topBlockers = useMemo(
    () => (
      report?.distribution?.supported_excluded_reason_groups?.length
        ? report.distribution.supported_excluded_reason_groups
        : report?.distribution?.excluded_reasons || []
    ).slice(0, 3),
    [report],
  )
  const candidateTypes = useMemo(
    () => (report?.distribution?.ready_by_action_type || []).slice(0, 3),
    [report],
  )
  const totals = report?.totals || {
    recommendations_checked: 0,
    ready_for_review: 0,
    approved_for_dry_run: 0,
    ready_for_dry_run: 0,
    first_batch_count: 0,
    excluded: 0,
  }
  const firstBatch = report?.first_batch || []
  const displayedFirstBatch = useMemo(() => firstBatch.slice(0, 3), [firstBatch])
  const metaPath = report?.meta_description_path
  const approvableFirstBatchIds = useMemo(
    () => displayedFirstBatch
      .filter((item) => !item.dry_run_available_now)
      .map((item) => item.action_id),
    [displayedFirstBatch],
  )
  const selectedApprovableIds = useMemo(
    () => selectedIds.filter((id) => approvableFirstBatchIds.includes(id)),
    [approvableFirstBatchIds, selectedIds],
  )
  const selectedCount = selectedApprovableIds.length
  const approvedPreviewIds = firstBatch
    .filter((item) => item.dry_run_available_now)
    .slice(0, 3)
    .map((item) => item.action_id)
  const previewReadyIds = useMemo(
    () => previewResults
      .filter((result) => result.status === "DRY_RUN_OK")
      .map((result) => result.action_id)
      .slice(0, 3),
    [previewResults],
  )

  useEffect(() => {
    if (!report) return
    const suggested = (report.first_batch || [])
      .slice(0, 3)
      .filter((item) => !item.dry_run_available_now)
      .map((item) => item.action_id)
    setSelectedIds((current) => {
      const available = new Set(suggested)
      const kept = current.filter((id) => available.has(id)).slice(0, 3)
      return kept.length > 0 ? kept : suggested
    })
  }, [report])

  async function refreshReport() {
    const data = await getApplyV0Candidates(projectId, 5)
    setReport(data)
  }

  async function handleApproveForPreview() {
    if (selectedApprovableIds.length === 0) return
    setApproving(true)
    setActionMessage(null)
    setPreviewResults([])
    setPublishResults([])
    try {
      const payload = await approveApplyV0DryRun(projectId, selectedApprovableIds)
      const skipped = payload.results.filter((item) => item.status !== "APPROVED_FOR_DRY_RUN")
      setActionMessage(
        skipped.length > 0
          ? `${payload.approved} approved for preview. ${skipped.length} item${skipped.length !== 1 ? "s" : ""} need review first.`
          : `${payload.approved} approved for preview. Nothing has been published.`,
      )
      await refreshReport()
    } catch (err) {
      setActionMessage(err instanceof Error ? err.message : "Could not approve these items for preview.")
    } finally {
      setApproving(false)
    }
  }

  async function handleRemovePreviewApproval(actionIds = approvedPreviewIds) {
    const ids = actionIds.slice(0, 3)
    if (ids.length === 0) return
    setRemovingApproval(true)
    setActionMessage(null)
    setPreviewResults([])
    setPublishResults([])
    try {
      const payload = await removeApplyV0DryRunApproval(projectId, ids)
      setActionMessage(
        payload.removed > 0
          ? `${payload.removed} preview approval${payload.removed !== 1 ? "s" : ""} removed. Nothing has been published.`
          : "No active preview approval was found.",
      )
      await refreshReport()
    } catch (err) {
      setActionMessage(err instanceof Error ? err.message : "Could not remove the preview approval.")
    } finally {
      setRemovingApproval(false)
    }
  }

  async function handlePreviewApproved() {
    if (approvedPreviewIds.length === 0) return
    setPreviewing(true)
    setActionMessage(null)
    setPreviewResults([])
    setPublishResults([])
    try {
      const payload = await dryRunApplyV0(projectId, approvedPreviewIds)
      setPreviewResults(payload.results || [])
      setActionMessage("Preview generated. Nothing has been published.")
      await refreshReport()
    } catch (err) {
      setActionMessage(err instanceof Error ? err.message : "Could not preview the approved changes.")
    } finally {
      setPreviewing(false)
    }
  }

  async function handlePublishPreviewed() {
    if (previewReadyIds.length === 0) return
    setPublishing(true)
    setActionMessage(null)
    setPublishResults([])
    try {
      const payload = await applyApplyV0(projectId, previewReadyIds)
      const results = payload.results || []
      setPublishResults(results)
      const appliedCount = results.filter((result) => result.status === "APPLIED").length
      const failedCount = results.length - appliedCount
      setActionMessage(
        failedCount > 0
          ? `${appliedCount} published. ${failedCount} item${failedCount !== 1 ? "s" : ""} need another check before publishing.`
          : `${appliedCount} meta description${appliedCount !== 1 ? "s" : ""} published. A rollback snapshot was saved.`,
      )
      setPreviewResults([])
      await refreshReport()
    } catch (err) {
      setActionMessage(err instanceof Error ? err.message : "Could not publish the previewed meta description.")
    } finally {
      setPublishing(false)
      setConfirmPublishOpen(false)
    }
  }

  return (
    <Card>
      <CardHeader className="pb-3">
        <div className="flex items-start justify-between gap-3">
          <div>
            <CardTitle className="text-base">First controlled publish test</CardTitle>
            <CardDescription>
              Small, safer changes to approve and preview before any publish.
            </CardDescription>
          </div>
          <ShieldCheck className="mt-1 h-4 w-4 text-green-600" />
        </div>
      </CardHeader>
      <CardContent>
        {loading ? (
          <div className="space-y-3">
            <Skeleton className="h-16 w-full rounded-lg" />
            <Skeleton className="h-20 w-full rounded-lg" />
          </div>
        ) : error ? (
          <div className="flex gap-2 rounded-md border border-amber-200 bg-amber-50 p-3 text-sm text-amber-800">
            <AlertCircle className="mt-0.5 h-4 w-4 shrink-0" />
            <p>{error}</p>
          </div>
        ) : !report ? null : (
          <div className="space-y-4">
            <div className="grid grid-cols-3 gap-2">
              <div className="rounded-md border border-border p-3">
                <p className="text-[11px] font-medium uppercase text-muted-foreground">To review</p>
                <p className="mt-1 font-data text-2xl font-bold tabular-nums">
                  {formatCount(totals.ready_for_review)}
                </p>
              </div>
              <div className="rounded-md border border-border p-3">
                <p className="text-[11px] font-medium uppercase text-muted-foreground">Preview approved</p>
                <p className="mt-1 font-data text-2xl font-bold tabular-nums">
                  {formatCount(totals.approved_for_dry_run)}
                </p>
              </div>
              <div className="rounded-md border border-border p-3">
                <p className="text-[11px] font-medium uppercase text-muted-foreground">Checked</p>
                <p className="mt-1 font-data text-2xl font-bold tabular-nums">
                  {formatCount(totals.recommendations_checked)}
                </p>
              </div>
            </div>

            {totals.ready_for_review > 0 ? (
              <div className="rounded-lg border border-green-200 bg-green-50/50 p-3 dark:border-green-900 dark:bg-green-950/20">
                <div className="flex items-start gap-2">
                  <CheckCircle2 className="mt-0.5 h-4 w-4 shrink-0 text-green-600" />
                  <div>
                    <p className="text-sm font-medium text-foreground">
                      Start with {formatCount(totals.ready_for_review)} low-risk change
                      {totals.ready_for_review !== 1 ? "s" : ""}
                    </p>
                    <p className="mt-1 text-xs text-muted-foreground">
                      Approval enables preview only. Nothing will be published without a separate confirmation.
                    </p>
                  </div>
                </div>
              </div>
            ) : (
              <div className="rounded-lg border border-dashed border-border p-3 text-sm text-muted-foreground">
                No low-risk changes are ready for the first controlled test yet.
              </div>
            )}

            {candidateTypes.length > 0 ? (
              <div className="space-y-2">
                <p className="text-xs font-medium uppercase text-muted-foreground">Ready change types</p>
                {candidateTypes.map((item) => (
                  <div key={item.key} className="flex items-center justify-between rounded-md border border-border px-3 py-2">
                    <span className="text-sm">{item.label}</span>
                    <Badge variant="secondary" className="font-data tabular-nums">{item.count}</Badge>
                  </div>
                ))}
              </div>
            ) : null}

            {metaPath && metaPath.checked > 0 && metaPath.needs_companion_seo_target > 0 ? (
              <div className="rounded-lg border border-blue-200 bg-blue-50/60 p-3 text-sm dark:border-blue-900 dark:bg-blue-950/20">
                <div className="flex items-start gap-2">
                  <AlertCircle className="mt-0.5 h-4 w-4 shrink-0 text-blue-700" />
                  <div className="min-w-0">
                    <p className="font-medium text-foreground">Meta descriptions need a safe WordPress SEO field</p>
                    <p className="mt-1 text-muted-foreground">
                      {formatCount(metaPath.needs_companion_seo_target)} product meta description
                      {metaPath.needs_companion_seo_target !== 1 ? "s" : ""} can become publish candidates after
                      SmartGEO Companion is installed and re-checked.
                    </p>
                    <div className="mt-2 flex flex-wrap gap-2">
                      <Badge variant="outline">Yoast/RankMath SEO field</Badge>
                      <Badge variant={metaPath.companion.seo_write_available ? "secondary" : "outline"}>
                        {metaPath.companion.seo_write_available ? "Companion ready" : "Companion needed"}
                      </Badge>
                    </div>
                  </div>
                </div>
              </div>
            ) : null}

            {metaPath && (metaPath.needs_public_verification || 0) > 0 ? (
              <div className="rounded-lg border border-amber-200 bg-amber-50/60 p-3 text-sm dark:border-amber-900 dark:bg-amber-950/20">
                <div className="flex items-start gap-2">
                  <AlertCircle className="mt-0.5 h-4 w-4 shrink-0 text-amber-700" />
                  <div className="min-w-0">
                    <p className="font-medium text-foreground">Category meta needs a live result check</p>
                    <p className="mt-1 text-muted-foreground">
                      {formatCount(metaPath.needs_public_verification)} category meta description
                      {metaPath.needs_public_verification !== 1 ? "s" : ""} can be previewed later after SmartGEO confirms the public page uses the updated SEO field.
                    </p>
                  </div>
                </div>
              </div>
            ) : null}

            {firstBatch.length > 0 ? (
              <div className="space-y-2">
                <p className="text-xs font-medium uppercase text-muted-foreground">Suggested first items</p>
                {displayedFirstBatch.map((item) => (
                  <div key={item.action_id} className="rounded-md border border-border px-3 py-2">
                    <div className="flex items-start justify-between gap-3">
                      <div className="flex min-w-0 items-start gap-2">
                        {item.dry_run_available_now ? (
                          <CheckCircle2 className="mt-0.5 h-4 w-4 shrink-0 text-green-600" aria-hidden="true" />
                        ) : (
                          <Checkbox
                            className="mt-0.5"
                            checked={selectedApprovableIds.includes(item.action_id)}
                            onCheckedChange={(checked) => {
                              setSelectedIds((current) => {
                                if (checked) {
                                  return Array.from(new Set([...current, item.action_id])).slice(0, 3)
                                }
                                return current.filter((id) => id !== item.action_id)
                              })
                            }}
                            aria-label={`Select ${item.action_label} for preview approval`}
                          />
                        )}
                        <span className="min-w-0">
                          <span className="block text-sm font-medium">{item.action_label}</span>
                          <span className="mt-1 block text-xs text-muted-foreground">
                            {friendlyMeasurementLabel(item.measurement_label, item.measurement_state)}
                          </span>
                        </span>
                      </div>
                      <div className="flex shrink-0 flex-col items-end gap-2">
                        <Badge variant={item.dry_run_available_now ? "default" : "outline"} className="text-xs">
                          {item.dry_run_available_now ? "Ready to preview" : "Approve first"}
                        </Badge>
                        {item.dry_run_available_now ? (
                          <Button
                            size="sm"
                            variant="ghost"
                            className="h-7 px-2 text-xs"
                            disabled={removingApproval || previewing || publishing}
                            onClick={() => handleRemovePreviewApproval([item.action_id])}
                          >
                            Remove approval
                          </Button>
                        ) : null}
                      </div>
                    </div>
                  </div>
                ))}
                <div className="flex flex-wrap gap-2 pt-1">
                  <Button
                    size="sm"
                    disabled={selectedCount === 0 || approving}
                    onClick={handleApproveForPreview}
                  >
                    {approving ? "Approving..." : `Approve for preview${selectedCount ? ` (${selectedCount})` : ""}`}
                  </Button>
                  <Button
                    size="sm"
                    variant="outline"
                    disabled={approvedPreviewIds.length === 0 || previewing}
                    onClick={handlePreviewApproved}
                  >
                    {previewing ? "Generating preview..." : `Preview approved${approvedPreviewIds.length ? ` (${approvedPreviewIds.length})` : ""}`}
                  </Button>
                  <Button
                    size="sm"
                    variant="ghost"
                    disabled={approvedPreviewIds.length === 0 || removingApproval || previewing || publishing}
                    onClick={() => handleRemovePreviewApproval()}
                  >
                    {removingApproval
                      ? "Removing..."
                      : `Remove approval${approvedPreviewIds.length !== 1 ? "s" : ""}${approvedPreviewIds.length ? ` (${approvedPreviewIds.length})` : ""}`}
                  </Button>
                </div>
              </div>
            ) : null}

            {actionMessage ? (
              <div className="rounded-md border border-border bg-muted/30 px-3 py-2 text-sm text-muted-foreground">
                {actionMessage}
              </div>
            ) : null}

            {previewResults.length > 0 ? (
              <div className="space-y-2 rounded-md border border-border p-3">
                <div className="flex flex-wrap items-center justify-between gap-2">
                  <p className="text-xs font-medium uppercase text-muted-foreground">Preview results</p>
                  <Button
                    size="sm"
                    disabled={previewReadyIds.length === 0 || publishing}
                    onClick={() => setConfirmPublishOpen(true)}
                  >
                    {publishing
                      ? "Publishing..."
                      : `Publish previewed${previewReadyIds.length ? ` (${previewReadyIds.length})` : ""}`}
                  </Button>
                </div>
                {previewResults.map((result) => (
                  <div key={result.action_id} className="space-y-1 text-sm">
                    <div className="flex items-center justify-between gap-3">
                      <span className="font-medium">{result.status === "DRY_RUN_OK" ? "Ready to publish" : "Needs attention"}</span>
                      <Badge variant={result.status === "DRY_RUN_OK" ? "secondary" : "outline"}>{result.status}</Badge>
                    </div>
                    {result.diff_preview ? (
                      <pre className="max-h-28 overflow-auto whitespace-pre-wrap rounded bg-muted p-2 text-xs text-muted-foreground">
                        {result.diff_preview}
                      </pre>
                    ) : result.status === "DRY_RUN_OK" ? (
                      <div className="space-y-2 rounded bg-muted p-2 text-xs">
                        <div>
                          <span className="font-medium text-foreground">Current: </span>
                          <span className="text-muted-foreground">{result.current_value || "No meta description yet"}</span>
                        </div>
                        <div>
                          <span className="font-medium text-foreground">Proposed: </span>
                          <span className="text-muted-foreground">{result.proposed_value || "No proposed value returned"}</span>
                        </div>
                        {result.provider ? (
                          <div className="text-muted-foreground">
                            SEO plugin: {result.provider === "yoast" ? "Yoast SEO" : result.provider}
                          </div>
                        ) : null}
                      </div>
                    ) : result.error ? (
                      <p className="text-xs text-muted-foreground">{result.error}</p>
                    ) : null}
                  </div>
                ))}
              </div>
            ) : null}

            {publishResults.length > 0 ? (
              <div className="space-y-2 rounded-md border border-border p-3">
                <p className="text-xs font-medium uppercase text-muted-foreground">Publish results</p>
                {publishResults.map((result) => (
                  <div key={`${result.action_id}-${result.execution_id || result.status}`} className="flex items-center justify-between gap-3 text-sm">
                    <span className="font-medium">{result.status === "APPLIED" ? "Published" : "Needs attention"}</span>
                    <Badge variant={result.status === "APPLIED" ? "secondary" : "outline"}>{result.status}</Badge>
                    {result.error ? <span className="min-w-0 flex-1 truncate text-xs text-muted-foreground">{result.error}</span> : null}
                  </div>
                ))}
              </div>
            ) : null}

            {topBlockers.length > 0 ? (
              <div className="space-y-2">
                <p className="text-xs font-medium uppercase text-muted-foreground">Why other items wait</p>
                {topBlockers.map((item) => (
                  <div key={item.key} className="flex items-center justify-between gap-3 text-sm">
                    <span className="text-muted-foreground">{friendlyBlockerLabel(item.label, item.key)}</span>
                    <span className="font-data font-semibold tabular-nums">{formatCount(item.count)}</span>
                  </div>
                ))}
              </div>
            ) : null}

            <div className="flex flex-wrap gap-2 border-t border-border pt-3">
              {onOpenRecommendations ? (
                <Button variant="outline" size="sm" className="gap-2" onClick={onOpenRecommendations}>
                  <Eye className="h-4 w-4" />
                  Review candidates
                </Button>
              ) : null}
              <Badge variant="outline" className="text-xs">
                Product Schema stays review-only
              </Badge>
            </div>
          </div>
        )}
      </CardContent>
      <AlertDialog open={confirmPublishOpen} onOpenChange={setConfirmPublishOpen}>
        <AlertDialogContent>
          <AlertDialogHeader>
            <AlertDialogTitle>Publish previewed meta description?</AlertDialogTitle>
            <AlertDialogDescription>
              This will update {previewReadyIds.length} Yoast SEO meta description
              {previewReadyIds.length !== 1 ? "s" : ""} in WordPress. Visible page content, Product Schema,
              titles, and alt text will not be changed.
            </AlertDialogDescription>
          </AlertDialogHeader>
          <div className="rounded-md border border-border bg-muted/30 p-3 text-sm text-muted-foreground">
            SmartGEO will re-check the preview before publishing and save the previous value for rollback.
          </div>
          <AlertDialogFooter>
            <AlertDialogCancel disabled={publishing}>Cancel</AlertDialogCancel>
            <AlertDialogAction disabled={publishing || previewReadyIds.length === 0} onClick={handlePublishPreviewed}>
              {publishing ? "Publishing..." : "Publish meta description"}
            </AlertDialogAction>
          </AlertDialogFooter>
        </AlertDialogContent>
      </AlertDialog>
    </Card>
  )
}
