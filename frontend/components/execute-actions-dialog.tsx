"use client"

import { useState, useEffect, useCallback, useRef } from "react"
import { Dialog, DialogContent, DialogDescription, DialogFooter, DialogHeader, DialogTitle } from "@/components/ui/dialog"
import { Button } from "@/components/ui/button"
import { Alert, AlertDescription, AlertTitle } from "@/components/ui/alert"
import { Badge } from "@/components/ui/badge"
import { Loader2, AlertTriangle, CheckCircle2, Play, CalendarClock, Eye, Clock3 } from "lucide-react"
import { ImpactEstimateCard } from "./impact-estimate-card"
import { ScheduleDialog } from "./schedule-dialog"
import { CompanionBadge, VisibleContentBadge, WritePolicyBadge } from "./write-policy-badge"
import { dryRunActions, estimateImpact, type DryRunResult, type ImpactEstimate } from "@/lib/executions-api"
import { formatExecutionMessage, formatExecutionStatus, formatWriteProvider, formatWriteTarget } from "@/lib/execution-copy"
import type { CmsStatusResponse } from "@/lib/connections-types"

interface ExecuteActionsDialogProps {
  projectId: string
  actionIds: string[]
  cmsStatus?: CmsStatusResponse | null
  open: boolean
  onOpenChange: (open: boolean) => void
  onExecute: (actionIds: string[]) => Promise<void>
  onSchedule: (actionIds: string[], date: string) => Promise<void>
}

function pluralize(count: number, singular: string, plural = `${singular}s`): string {
  return `${count} ${count === 1 ? singular : plural}`
}

function resetScrollPosition(element: HTMLDivElement | null): void {
  if (element) {
    element.scrollTop = 0
  }
}

export function ExecuteActionsDialog({
  projectId,
  actionIds,
  cmsStatus,
  open,
  onOpenChange,
  onExecute,
  onSchedule
}: ExecuteActionsDialogProps) {
  const [dryRunResults, setDryRunResults] = useState<DryRunResult[]>([])
  const [impactEstimate, setImpactEstimate] = useState<ImpactEstimate | null>(null)
  const [loading, setLoading] = useState(false)
  const [error, setError] = useState<string | null>(null)
  const [isExecuting, setIsExecuting] = useState(false)
  const [scheduleOpen, setScheduleOpen] = useState(false)
  const previewScrollRef = useRef<HTMLDivElement>(null)

  const loadPreviews = useCallback(async () => {
    setLoading(true)
    setError(null)
    resetScrollPosition(previewScrollRef.current)
    try {
      const dryRunRes = await dryRunActions(projectId, actionIds)
      setDryRunResults(dryRunRes.results)
      const allPreviewable =
        dryRunRes.results.length === actionIds.length
        && dryRunRes.results.every((result) => result.status === "DRY_RUN_OK")
      if (allPreviewable) {
        const impactRes = await estimateImpact(projectId, actionIds).catch(() => null)
        setImpactEstimate(impactRes)
      } else {
        setImpactEstimate(null)
      }
    } catch (err: unknown) {
      const msg = err instanceof Error ? err.message : "Failed to load preview"
      if (msg.includes("405") || msg.includes("Method Not Allowed")) {
        setError("Publishing is currently unavailable. Please check that your CMS is connected and supports safe publishing from SmartGEO.")
      } else {
        setError(msg)
      }
    } finally {
      setLoading(false)
    }
  }, [actionIds, projectId])

  useEffect(() => {
    if (open && actionIds.length > 0) {
      void loadPreviews()
    } else {
      setDryRunResults([])
      setImpactEstimate(null)
      setError(null)
    }
  }, [actionIds, loadPreviews, open])

  useEffect(() => {
    if (open && !loading) {
      resetScrollPosition(previewScrollRef.current)
    }
  }, [dryRunResults.length, loading, open])

  const handleExecute = async () => {
    setIsExecuting(true)
    setError(null)
    try {
      await onExecute(actionIds)
      onOpenChange(false)
    } catch (err: unknown) {
      const msg = err instanceof Error ? err.message : "Failed to publish changes"
      if (msg.includes("405") || msg.includes("Method Not Allowed")) {
        setError("Publishing is currently unavailable. Please check that your CMS is properly connected.")
      } else {
        setError(msg)
      }
    } finally {
      setIsExecuting(false)
    }
  }

  const handleSchedule = async (date: string) => {
    setIsExecuting(true)
    setError(null)
    try {
      await onSchedule(actionIds, date)
      onOpenChange(false)
    } catch (err: unknown) {
      const msg = err instanceof Error ? err.message : "Failed to schedule publishing"
      if (msg.includes("405") || msg.includes("Method Not Allowed")) {
        setError("Scheduling is currently unavailable. Please check that your CMS is properly connected.")
      } else {
        setError(msg)
      }
    } finally {
      setIsExecuting(false)
    }
  }

  const warningsCount = dryRunResults.reduce((acc, res) => acc + (res.warnings?.length || 0), 0)
  const isSkipStatus = (status: DryRunResult["status"]) =>
    status === "SKIPPED_NOT_APPROVED"
    || status === "SKIPPED_UNSUPPORTED"
    || status === "SKIPPED_ALREADY_CLAIMED"
  const isFailStatus = (status: DryRunResult["status"]) => status === "ERROR"
  const skipCount = dryRunResults.filter((r) => isSkipStatus(r.status)).length
  const alreadyClaimedCount = dryRunResults.filter((r) => r.status === "SKIPPED_ALREADY_CLAIMED").length
  const manualOrApprovalSkipCount = dryRunResults.filter(
    (r) => r.status === "SKIPPED_NOT_APPROVED" || r.status === "SKIPPED_UNSUPPORTED",
  ).length
  const failCount = dryRunResults.filter((r) => isFailStatus(r.status)).length
  const hasBlockingResults = skipCount + failCount > 0
  const allSelectedActionsPreviewable =
    dryRunResults.length === actionIds.length
    && actionIds.length > 0
    && !hasBlockingResults
  const manualReviewCount = dryRunResults.filter((result) => result.mode === "manual_review").length
  const stalenessNotes = [
    cmsStatus?.last_sync_at ? `Last CMS sync: ${new Date(cmsStatus.last_sync_at).toLocaleString()}` : null,
    cmsStatus?.updated_at ? `Connection updated: ${new Date(cmsStatus.updated_at).toLocaleString()}` : null,
    cmsStatus?.companion_version ? `Companion version: ${cmsStatus.companion_version}` : null,
    cmsStatus?.seo_provider ? `SEO plugin: ${formatWriteProvider(cmsStatus.seo_provider)}` : null,
  ].filter((item): item is string => Boolean(item))

  return (
    <>
      <Dialog open={open} onOpenChange={onOpenChange}>
        <DialogContent className="!flex h-[min(94vh,760px)] flex-col overflow-hidden sm:max-w-[900px]">
          <DialogHeader className="shrink-0 pr-8">
            <DialogTitle className="flex items-center gap-2">
              <Play className="h-5 w-5 text-primary" />
              {hasBlockingResults ? "Changes Need Attention" : `Review ${actionIds.length} Change${actionIds.length !== 1 ? "s" : ""}`}
            </DialogTitle>
            <DialogDescription>
              {hasBlockingResults
                ? "These changes need a safe CMS path before they can be published."
                : "Preview the CMS update before publishing."}
            </DialogDescription>
          </DialogHeader>

          {loading ? (
            <div className="flex flex-col items-center justify-center py-12 text-muted-foreground">
              <Loader2 className="h-8 w-8 animate-spin mb-4" />
              <p>Preparing the preview and estimating impact...</p>
            </div>
          ) : error ? (
            <Alert variant="destructive">
              <AlertTriangle className="h-4 w-4" />
              <AlertTitle>Error</AlertTitle>
              <AlertDescription>{error}</AlertDescription>
            </Alert>
          ) : (
            <div ref={previewScrollRef} className="min-h-0 flex-1 space-y-4 overflow-y-auto pb-4 pr-1">
              {(warningsCount > 0 || skipCount > 0 || failCount > 0) && (
                <Alert variant="destructive" className="tone-warn">
                  <AlertTriangle className="h-4 w-4" />
                  <AlertTitle>Attention Required</AlertTitle>
                  <AlertDescription>
                    {failCount > 0 && <div>{pluralize(failCount, "change")} could not be previewed.</div>}
                    {manualOrApprovalSkipCount > 0 && <div>{pluralize(manualOrApprovalSkipCount, "change")} still need manual work or approval.</div>}
                    {alreadyClaimedCount > 0 && <div>{pluralize(alreadyClaimedCount, "change")} already scheduled or running.</div>}
                    {manualReviewCount > 0 && <div>{pluralize(manualReviewCount, "change")} blocked by safety rules.</div>}
                    {warningsCount > 0 && <div>{pluralize(warningsCount, "note")} came up during the preview.</div>}
                  </AlertDescription>
                </Alert>
              )}

              <div className="flex flex-col rounded-md border border-hair">
                <div className="bg-[var(--s-sunken)] px-4 py-2 text-sm font-medium border-b border-hair flex items-center gap-2">
                  <Eye className="h-4 w-4" />
                  Final preview
                </div>
                <div className={dryRunResults.length > 2 ? "max-h-[300px] overflow-y-auto p-4" : "p-4"}>
                  <div className="space-y-4">
                    {dryRunResults.map((result, i) => {
                      const hasCurrentValue = String(result.current_value ?? "").trim().length > 0

                      return (
                        <div key={i} className="border border-hair rounded-md bg-fg-faint p-2 text-sm">
                        <div className="flex items-center justify-between mb-1">
                          <span className="text-xs text-muted-foreground">Change {i + 1}</span>
                          <div className="flex flex-wrap items-center justify-end gap-2">
                            {result.mode ? (
                              <WritePolicyBadge mode={result.mode} />
                            ) : null}
                            {result.provider ? <Badge variant="outline">{formatWriteProvider(result.provider)}</Badge> : null}
                            {result.mode === "companion_enhanced" ? <CompanionBadge /> : null}
                            {result.applies_to_visible_content ? <VisibleContentBadge /> : null}
                            <Badge
                              variant={
                                result.status === "DRY_RUN_OK" ? "default" : 
                                isSkipStatus(result.status) ? "secondary" : "destructive"
                              }
                              className={
                                result.status === "DRY_RUN_OK" ? "tone-ok" :
                                isSkipStatus(result.status) ? "tone-neutral" : "tone-bad"
                              }
                            >
                              {formatExecutionStatus(result.status)}
                            </Badge>
                          </div>
                        </div>

                        {result.write_target ? (
                          <div className="mb-1 text-xs text-muted-foreground">
                            {formatWriteTarget(result.write_target)}
                          </div>
                        ) : null}
                        
                        {result.error && (
                          <div className="text-bad text-xs mt-1 mb-2">{formatExecutionMessage(result.error)}</div>
                        )}
                        
                        {result.warnings && result.warnings.length > 0 && (
                          <div className="tone-warn p-2 rounded text-xs mb-2">
                            <ul className="list-disc pl-4">
                              {result.warnings.map((w, j) => <li key={j}>{w}</li>)}
                            </ul>
                          </div>
                        )}

                        {(result.current_value !== undefined || result.proposed_value !== undefined) ? (
                          <div className="mt-2 space-y-2">
                            <div className="space-y-2">
                              {hasCurrentValue ? (
                                <div className="grid grid-cols-1 md:grid-cols-2 gap-2">
                                  <div className="rounded-md border border-[var(--bad-line)] bg-fg-faint overflow-hidden flex flex-col">
                                    <div className="bg-[var(--bad-bg)] px-3 py-1.5 text-xs font-medium text-[var(--bad)] border-b border-[var(--bad-line)] flex items-center justify-between">
                                      <span>Current version</span>
                                      <span className="text-[10px] text-ink-3">Before publishing</span>
                                    </div>
                                    <div className="p-3 text-sm text-ink-2 whitespace-pre-wrap wrap-break-word flex-1">
                                      {result.current_value}
                                    </div>
                                  </div>
                                  <div className="rounded-md border border-[var(--ok-line)] bg-fg-faint overflow-hidden flex flex-col">
                                    <div className="bg-[var(--ok-bg)] px-3 py-1.5 text-xs font-medium text-[var(--ok)] border-b border-[var(--ok-line)] flex items-center justify-between">
                                      <span>New version</span>
                                      <span className="text-[10px] text-ink-3">Preview only</span>
                                    </div>
                                    <div className="p-3 text-sm text-ink-2 whitespace-pre-wrap wrap-break-word flex-1">
                                      {result.proposed_value || <span className="italic text-ink-3">Empty</span>}
                                    </div>
                                  </div>
                                </div>
                              ) : (
                                <>
                                  <div className="rounded-md border border-hair bg-[var(--s-sunken)] px-3 py-2 text-xs text-ink-3">
                                    Current version: empty
                                  </div>
                                  <div className="rounded-md border border-[var(--ok-line)] bg-fg-faint overflow-hidden">
                                    <div className="bg-[var(--ok-bg)] px-3 py-1.5 text-xs font-medium text-[var(--ok)] border-b border-[var(--ok-line)] flex items-center justify-between">
                                      <span>New version</span>
                                      <span className="text-[10px] text-ink-3">Preview only</span>
                                    </div>
                                    <div className="p-3 text-sm text-ink-2 whitespace-pre-wrap wrap-break-word">
                                      {result.proposed_value || <span className="italic text-ink-3">Empty</span>}
                                    </div>
                                  </div>
                                </>
                              )}
                            </div>
                          </div>
                        ) : result.faq_preview ? (
                          <div className="mt-4 space-y-3">
                            <div className="text-xs font-medium text-muted-foreground uppercase tracking-wider">FAQ preview</div>
                            <div className="rounded-md border border-hair bg-[var(--s-sunken)] p-3 text-xs text-ink-3">
                              Current state: {result.faq_preview.current_enabled ? "Visible FAQ already enabled" : "No FAQ block rendered yet"}
                            </div>
                            <div className="space-y-2">
                              {(result.faq_preview.proposed_items || []).map((item, idx) => (
                                <div key={`${result.action_id}-faq-${idx}`} className="rounded-md border border-[var(--ok-line)] bg-fg-faint p-3">
                                  <div className="text-xs font-semibold text-[var(--ok)]">Q{idx + 1}. {item.question || "Question"}</div>
                                  <div className="mt-1 text-sm text-foreground">{item.answer || "No answer"}</div>
                                  {item.evidence_excerpt && (
                                    <div className="mt-2 text-xs text-muted-foreground">Evidence: {item.evidence_excerpt}</div>
                                  )}
                                </div>
                              ))}
                            </div>
                            {result.faq_preview.jsonld && (
                              <pre className="bg-[var(--s-sunken)] border border-hair p-3 rounded-md text-xs text-ink-2 overflow-x-auto whitespace-pre-wrap font-mono">
                                {JSON.stringify(result.faq_preview.jsonld, null, 2)}
                              </pre>
                            )}
                          </div>
                        ) : result.diff_preview ? (
                          <div className="mt-4">
                            <div className="text-xs font-medium text-muted-foreground uppercase tracking-wider mb-2">Changes</div>
                            <pre className="bg-[var(--s-sunken)] border border-hair p-3 rounded-md text-xs text-ink-2 overflow-x-auto whitespace-pre-wrap font-mono">
                              {result.diff_preview}
                            </pre>
                          </div>
                        ) : null}
                        </div>
                      )
                    })}
                  </div>
                </div>
              </div>

              {allSelectedActionsPreviewable ? <ImpactEstimateCard estimate={impactEstimate} /> : null}

              {stalenessNotes.length > 0 && (
                <Alert>
                  <Clock3 className="h-4 w-4" />
                  <AlertTitle>Connection context</AlertTitle>
                  <AlertDescription>
                    {stalenessNotes.map((item) => (
                      <div key={item}>{item}</div>
                    ))}
                  </AlertDescription>
                </Alert>
              )}
            </div>
          )}

          <DialogFooter className="relative z-10 shrink-0 border-t border-hair bg-[var(--s-raised-hi)] pt-4">
            <Button variant="outline" onClick={() => onOpenChange(false)} disabled={isExecuting}>
              Cancel
            </Button>
            <Button 
              variant="secondary" 
              onClick={() => setScheduleOpen(true)} 
              disabled={loading || !!error || isExecuting || !allSelectedActionsPreviewable}
              className="gap-2"
            >
              <CalendarClock className="h-4 w-4" />
              Schedule
            </Button>
            <Button 
              onClick={handleExecute} 
              disabled={loading || !!error || isExecuting || !allSelectedActionsPreviewable}
              className="gap-2"
            >
              {isExecuting ? <Loader2 className="h-4 w-4 animate-spin" /> : <CheckCircle2 className="h-4 w-4" />}
              Publish now
            </Button>
          </DialogFooter>
        </DialogContent>
      </Dialog>

      <ScheduleDialog 
        open={scheduleOpen} 
        onOpenChange={setScheduleOpen} 
        onSchedule={handleSchedule}
        actionCount={actionIds.length}
      />
    </>
  )
}
