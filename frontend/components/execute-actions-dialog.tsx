"use client"

import { useState, useEffect, useCallback } from "react"
import { Dialog, DialogContent, DialogDescription, DialogFooter, DialogHeader, DialogTitle } from "@/components/ui/dialog"
import { Button } from "@/components/ui/button"
import { ScrollArea } from "@/components/ui/scroll-area"
import { Alert, AlertDescription, AlertTitle } from "@/components/ui/alert"
import { Badge } from "@/components/ui/badge"
import { Loader2, AlertTriangle, CheckCircle2, Play, CalendarClock, Eye, Clock3 } from "lucide-react"
import { ImpactEstimateCard } from "./impact-estimate-card"
import { ScheduleDialog } from "./schedule-dialog"
import { CompanionBadge, VisibleContentBadge, WritePolicyBadge } from "./write-policy-badge"
import { dryRunActions, estimateImpact, type DryRunResult, type ImpactEstimate } from "@/lib/executions-api"
import { formatExecutionMessage, formatExecutionStatus } from "@/lib/execution-copy"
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

  const loadPreviews = useCallback(async () => {
    setLoading(true)
    setError(null)
    try {
      const [dryRunRes, impactRes] = await Promise.all([
        dryRunActions(projectId, actionIds),
        estimateImpact(projectId, actionIds).catch(() => null), // Do not block if estimate fails
      ])
      setDryRunResults(dryRunRes.results)
      if (impactRes) setImpactEstimate(impactRes)
    } catch (err: unknown) {
      const msg = err instanceof Error ? err.message : "Failed to load preview"
      if (msg.includes("405") || msg.includes("Method Not Allowed")) {
        setError("Publishing is currently unavailable. Please check that your CMS is connected and supports one-click publishing.")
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
  const allSelectedActionsBlocked = skipCount + failCount === actionIds.length && actionIds.length > 0
  const manualReviewCount = dryRunResults.filter((result) => result.mode === "manual_review").length
  const stalenessNotes = [
    cmsStatus?.last_sync_at ? `Last CMS sync: ${new Date(cmsStatus.last_sync_at).toLocaleString()}` : null,
    cmsStatus?.updated_at ? `Connection updated: ${new Date(cmsStatus.updated_at).toLocaleString()}` : null,
    cmsStatus?.companion_version ? `Companion version: ${cmsStatus.companion_version}` : null,
    cmsStatus?.seo_provider ? `SEO provider: ${cmsStatus.seo_provider}` : null,
  ].filter((item): item is string => Boolean(item))

  return (
    <>
      <Dialog open={open} onOpenChange={onOpenChange}>
        <DialogContent className="max-h-[90vh] sm:max-w-175 flex flex-col">
          <DialogHeader>
            <DialogTitle className="flex items-center gap-2">
              <Play className="h-5 w-5 text-primary" />
              Review {actionIds.length} Change{actionIds.length !== 1 ? 's' : ''}
            </DialogTitle>
            <DialogDescription>
              Preview the changes before publishing them to your CMS.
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
            <div className="flex flex-col gap-4 overflow-hidden">
              <ImpactEstimateCard estimate={impactEstimate} />

              {(warningsCount > 0 || skipCount > 0 || failCount > 0) && (
                <Alert variant="destructive" className="bg-destructive/10 text-destructive border-destructive/20">
                  <AlertTriangle className="h-4 w-4" />
                  <AlertTitle>Attention Required</AlertTitle>
                  <AlertDescription>
                    {failCount > 0 && <div>{failCount} change(s) could not be published.</div>}
                    {manualOrApprovalSkipCount > 0 && <div>{manualOrApprovalSkipCount} change(s) still need manual work or approval.</div>}
                    {alreadyClaimedCount > 0 && <div>{alreadyClaimedCount} change(s) are already scheduled or running.</div>}
                    {manualReviewCount > 0 && <div>{manualReviewCount} change(s) are blocked by write-safety rules.</div>}
                    {warningsCount > 0 && <div>{warningsCount} note(s) came up during the preview.</div>}
                  </AlertDescription>
                </Alert>
              )}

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

              <div className="flex-1 overflow-hidden flex flex-col border rounded-md">
                <div className="bg-muted px-4 py-2 text-sm font-medium border-b flex items-center gap-2">
                  <Eye className="h-4 w-4" />
                  Preview before publishing
                </div>
                <ScrollArea className="flex-1 p-4 max-h-75">
                  <div className="space-y-4">
                    {dryRunResults.map((result, i) => (
                      <div key={i} className="border rounded-md p-3 text-sm">
                        <div className="flex items-center justify-between mb-2">
                          <span className="font-mono text-xs text-muted-foreground">
                            ID: {result.action_id ? result.action_id.slice(-6) : "n/a"}
                          </span>
                          <div className="flex flex-wrap items-center justify-end gap-2">
                            {result.mode ? (
                              <WritePolicyBadge mode={result.mode} />
                            ) : null}
                            {result.provider ? <Badge variant="outline">{result.provider}</Badge> : null}
                            {result.mode === "companion_enhanced" ? <CompanionBadge /> : null}
                            {result.applies_to_visible_content ? <VisibleContentBadge /> : null}
                            <Badge
                              variant={
                                result.status === "DRY_RUN_OK" ? "default" : 
                                isSkipStatus(result.status) ? "secondary" : "destructive"
                              }
                            >
                              {formatExecutionStatus(result.status)}
                            </Badge>
                          </div>
                        </div>

                        {result.write_target ? (
                          <div className="mb-2 text-xs text-muted-foreground">
                            Target: <span className="font-mono">{result.write_target}</span>
                          </div>
                        ) : null}
                        
                        {result.error && (
                          <div className="text-destructive text-xs mt-1 mb-2">{formatExecutionMessage(result.error)}</div>
                        )}
                        
                        {result.warnings && result.warnings.length > 0 && (
                          <div className="bg-amber-500/10 text-amber-600 p-2 rounded text-xs mb-2">
                            <ul className="list-disc pl-4">
                              {result.warnings.map((w, j) => <li key={j}>{w}</li>)}
                            </ul>
                          </div>
                        )}

                        {(result.current_value !== undefined || result.proposed_value !== undefined) ? (
                          <div className="mt-4 space-y-2">
                            <div className="text-xs font-medium text-muted-foreground uppercase tracking-wider">Changes for {result.field || 'field'}</div>
                            <div className="grid grid-cols-1 md:grid-cols-2 gap-2">
                              <div className="rounded-md border border-destructive/20 bg-destructive/5 overflow-hidden flex flex-col">
                                <div className="bg-destructive/10 px-3 py-1.5 text-xs font-medium text-destructive border-b border-destructive/10 flex items-center justify-between">
                                  <span>Current version</span>
                                  <span className="text-[10px] opacity-70">Before publishing</span>
                                </div>
                                <div className="p-3 text-sm text-destructive/90 whitespace-pre-wrap wrap-break-word flex-1">
                                  {result.current_value || <span className="italic opacity-50">Empty</span>}
                                </div>
                              </div>
                              <div className="rounded-md border border-emerald-500/20 bg-emerald-500/5 overflow-hidden flex flex-col">
                                <div className="bg-emerald-500/10 px-3 py-1.5 text-xs font-medium text-emerald-600 border-b border-emerald-500/10 flex items-center justify-between">
                                  <span>New version</span>
                                  <span className="text-[10px] opacity-70">Ready to publish</span>
                                </div>
                                <div className="p-3 text-sm text-emerald-600/90 whitespace-pre-wrap wrap-break-word flex-1">
                                  {result.proposed_value || <span className="italic opacity-50">Empty</span>}
                                </div>
                              </div>
                            </div>
                          </div>
                        ) : result.faq_preview ? (
                          <div className="mt-4 space-y-3">
                            <div className="text-xs font-medium text-muted-foreground uppercase tracking-wider">FAQ preview</div>
                            <div className="rounded-md border border-border bg-muted/20 p-3 text-xs text-muted-foreground">
                              Current state: {result.faq_preview.current_enabled ? "Visible FAQ already enabled" : "No FAQ block rendered yet"}
                            </div>
                            <div className="space-y-2">
                              {(result.faq_preview.proposed_items || []).map((item, idx) => (
                                <div key={`${result.action_id}-faq-${idx}`} className="rounded-md border border-emerald-500/20 bg-emerald-500/5 p-3">
                                  <div className="text-xs font-semibold text-emerald-700">Q{idx + 1}. {item.question || "Question"}</div>
                                  <div className="mt-1 text-sm text-foreground">{item.answer || "No answer"}</div>
                                  {item.evidence_excerpt && (
                                    <div className="mt-2 text-xs text-muted-foreground">Evidence: {item.evidence_excerpt}</div>
                                  )}
                                </div>
                              ))}
                            </div>
                            {result.faq_preview.jsonld && (
                              <pre className="bg-muted/50 border p-3 rounded-md text-xs overflow-x-auto whitespace-pre-wrap font-mono">
                                {JSON.stringify(result.faq_preview.jsonld, null, 2)}
                              </pre>
                            )}
                          </div>
                        ) : result.diff_preview ? (
                          <div className="mt-4">
                            <div className="text-xs font-medium text-muted-foreground uppercase tracking-wider mb-2">Changes</div>
                            <pre className="bg-muted/50 border p-3 rounded-md text-xs overflow-x-auto whitespace-pre-wrap font-mono">
                              {result.diff_preview}
                            </pre>
                          </div>
                        ) : null}
                      </div>
                    ))}
                  </div>
                </ScrollArea>
              </div>
            </div>
          )}

          <DialogFooter className="mt-4">
            <Button variant="outline" onClick={() => onOpenChange(false)} disabled={isExecuting}>
              Cancel
            </Button>
            <Button 
              variant="secondary" 
              onClick={() => setScheduleOpen(true)} 
              disabled={loading || !!error || isExecuting || allSelectedActionsBlocked}
              className="gap-2"
            >
              <CalendarClock className="h-4 w-4" />
              Schedule
            </Button>
            <Button 
              onClick={handleExecute} 
              disabled={loading || !!error || isExecuting || allSelectedActionsBlocked}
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
