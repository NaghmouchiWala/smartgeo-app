"use client"

import { useEffect, useState } from "react"
import { Card, CardContent, CardDescription, CardHeader, CardTitle } from "@/components/ui/card"
import { Badge } from "@/components/ui/badge"
import { Button } from "@/components/ui/button"
import { ScrollArea } from "@/components/ui/scroll-area"
import { Loader2, Undo2, CheckCircle2, XCircle, Clock, AlertCircle, Wrench } from "lucide-react"
import { getExecutionTimeline, cancelScheduledExecution, type ExecutionTimelineEvent } from "@/lib/executions-api"
import { formatActionType } from "@/lib/constants"
import { formatExecutionMessage, formatExecutionStatus } from "@/lib/execution-copy"
import { RollbackDialog } from "./rollback-dialog"
import { CompanionBadge, VisibleContentBadge, WritePolicyBadge } from "./write-policy-badge"
import { useToast } from "@/hooks/use-toast"

interface ExecutionTimelineProps {
  projectId: string
  pageId?: string
  refreshTrigger?: number
  onExecutionChanged?: () => void | Promise<void>
}

function formatWriteTarget(target?: string | null): string {
  if (!target) return ""
  const labels: Record<string, string> = {
    wp_media_alt_text: "Image alt text",
    wp_title: "Page title",
    wp_meta_description_chain: "Meta description",
    companion_seo_title: "SEO title",
    companion_seo_meta_description: "SEO meta description",
    companion_faq: "FAQ schema",
    shopify_title: "Page title",
    shopify_metafields_global_description_tag: "Meta description",
    product_name: "Product name",
    manual_only: "Manual update",
    structured_data: "Product Schema",
  }
  return labels[target] || target.replaceAll("_", " ")
}

function formatProvider(provider?: string | null): string {
  const value = (provider || "").trim().toLowerCase()
  const labels: Record<string, string> = {
    yoast: "Yoast SEO",
    rankmath: "Rank Math",
    native: "WordPress",
    wordpress: "WordPress",
    shopify: "Shopify",
    unknown: "CMS",
  }
  return labels[value] || provider || ""
}

export function ExecutionTimeline({ projectId, pageId, refreshTrigger = 0, onExecutionChanged }: ExecutionTimelineProps) {
  const [events, setEvents] = useState<ExecutionTimelineEvent[]>([])
  const [loading, setLoading] = useState(true)
  const [error, setError] = useState<string | null>(null)
  const [rollbackExecutionId, setRollbackExecutionId] = useState<string | null>(null)
  const [rollbackOpen, setRollbackOpen] = useState(false)
  const [localRefresh, setLocalRefresh] = useState(0)
  const [cancellingId, setCancellingId] = useState<string | null>(null)
  const { toast } = useToast()

  useEffect(() => {
    const loadTimeline = async () => {
      setLoading(true)
      try {
        const res = await getExecutionTimeline(projectId, pageId)
        setEvents(res.items)
      } catch (err: unknown) {
        const msg = err instanceof Error ? err.message : "Failed to load timeline"
        if (msg.includes("404") || msg.includes("CMS connection not found")) {
          setError("No CMS connection found. Please connect your CMS to view the execution timeline.")
        } else {
          setError(msg)
        }
      } finally {
        setLoading(false)
      }
    }
    loadTimeline()
  }, [projectId, pageId, refreshTrigger, localRefresh])

  const handleRollbackClick = (executionId: string) => {
    setRollbackExecutionId(executionId)
    setRollbackOpen(true)
  }

  const handleRollbackSuccess = () => {
    setLocalRefresh(prev => prev + 1)
    void onExecutionChanged?.()
  }

  const handleCancelClick = async (executionId: string) => {
    setCancellingId(executionId)
    try {
      await cancelScheduledExecution(projectId, executionId)
      toast({
        title: "Scheduled publish cancelled",
        description: "The schedule was removed. Publish eligibility will refresh from the latest action state.",
      })
      setLocalRefresh(prev => prev + 1)
      await onExecutionChanged?.()
    } catch (err: unknown) {
      const msg = err instanceof Error ? err.message : "Failed to cancel scheduled publish"
      toast({
        title: "Cancellation failed",
        description: msg,
        variant: "destructive",
      })
    } finally {
      setCancellingId(null)
    }
  }

  if (loading && events.length === 0) {
    return (
      <Card>
        <CardHeader>
          <CardTitle>Publishing Timeline</CardTitle>
          <CardDescription>Publishing history</CardDescription>
        </CardHeader>
        <CardContent className="flex justify-center py-8">
          <Loader2 className="h-8 w-8 animate-spin text-muted-foreground" />
        </CardContent>
      </Card>
    )
  }

  return (
    <Card>
        <CardHeader>
        <CardTitle>Publishing Timeline</CardTitle>
        <CardDescription>
          {pageId ? "Previews, scheduled updates, published changes, and reversions for this page" : "Previews, scheduled updates, published changes, and reversions across the project"}
        </CardDescription>
      </CardHeader>
      <CardContent>
        {error ? (
          <div className="text-sm text-destructive p-4 bg-destructive/10 rounded-md">{error}</div>
        ) : events.length === 0 ? (
          <div className="text-sm text-muted-foreground text-center py-8">
            No execution history found.
          </div>
        ) : (
          <ScrollArea className="h-100 pr-4">
            <div className="space-y-6 relative before:absolute before:inset-0 before:ml-5 before:-translate-x-px md:before:mx-auto md:before:translate-x-0 before:h-full before:w-0.5 before:bg-linear-to-b before:from-transparent before:via-border before:to-transparent">
              {events.map((event) => {
                const isApplied = event.status === "APPLIED"
                const isRolledBack = event.status === "ROLLED_BACK"
                const isFailed = event.status.includes("FAILED") || event.status === "ROLLBACK_CONFLICT"
                const isScheduled = event.status === "SCHEDULED"
                const isCancelled = event.status === "CANCELLED"

                return (
                  <div key={event.id} className="relative flex items-center justify-between md:justify-normal md:odd:flex-row-reverse group is-active">
                    <div className={`flex items-center justify-center w-10 h-10 rounded-full border-4 border-background shrink-0 md:order-1 md:group-odd:-translate-x-1/2 md:group-even:translate-x-1/2 shadow-sm ${
                      isApplied ? "bg-emerald-500 text-white" :
                      isRolledBack ? "bg-amber-500 text-white" :
                      isFailed ? "bg-destructive text-white" :
                      isScheduled ? "bg-blue-500 text-white" :
                      isCancelled ? "bg-muted-foreground text-white" :
                      "bg-blue-500 text-white"
                    }`}>
                      {isApplied ? <CheckCircle2 className="h-5 w-5" /> :
                       isRolledBack ? <Undo2 className="h-5 w-5" /> :
                       isFailed ? <XCircle className="h-5 w-5" /> :
                       isCancelled ? <XCircle className="h-5 w-5" /> :
                       <Clock className="h-5 w-5" />}
                    </div>
                    
                    <div className="w-[calc(100%-4rem)] md:w-[calc(50%-2.5rem)] p-4 rounded-lg border bg-card shadow-sm">
                      <div className="flex items-center justify-between mb-1">
                        <div className="text-xs text-muted-foreground font-medium">
                          {new Date(event.updated_at).toLocaleString()}
                        </div>
                        <div className="flex items-center gap-2">
                          {event.reconcile_needed && (
                            <Badge variant="secondary" className="gap-1 border-amber-200 bg-amber-50 text-amber-700 dark:border-amber-900 dark:bg-amber-950/30 dark:text-amber-300">
                              <Wrench className="h-3 w-3" />
                              Reconcile
                            </Badge>
                          )}
                          <Badge variant={isApplied ? "default" : isRolledBack ? "outline" : isFailed ? "destructive" : "secondary"}>
                            {formatExecutionStatus(event.status)}
                          </Badge>
                        </div>
                      </div>
                      
                      <h4 className="font-semibold text-sm mb-1">{formatActionType(event.action_type)}</h4>
                      <div className="mb-2 flex flex-wrap items-center gap-2">
                        {event.write_mode ? (
                          <WritePolicyBadge mode={event.write_mode as "auto_safe" | "companion_enhanced" | "manual_review"} />
                        ) : null}
                        {event.write_provider ? <Badge variant="outline">{formatProvider(event.write_provider)}</Badge> : null}
                        {event.write_mode === "companion_enhanced" ? <CompanionBadge /> : null}
                        {event.applies_to_visible_content ? <VisibleContentBadge /> : null}
                      </div>
                      {event.write_target ? (
                        <div className="mb-2 text-xs text-muted-foreground">
                          Update area: <span>{formatWriteTarget(event.write_target)}</span>
                        </div>
                      ) : null}
                      {!pageId && (
                        <div className="text-xs text-muted-foreground truncate mb-2" title={event.url}>
                          {event.url}
                        </div>
                      )}
                      
                      {event.reconcile_needed && (
                        <div className="text-xs text-amber-800 bg-amber-100 dark:text-amber-300 dark:bg-amber-950/30 p-2 rounded mt-2 flex items-start gap-1">
                          <Wrench className="h-3 w-3 shrink-0 mt-0.5" />
                          <span>Manual reconciliation needed. SmartGEO could not confirm the final CMS state for this execution.</span>
                        </div>
                      )}

                      {event.error_detail && (
                        <div className="text-xs text-destructive bg-destructive/10 p-2 rounded mt-2 flex items-start gap-1">
                          <AlertCircle className="h-3 w-3 shrink-0 mt-0.5" />
                          <span>{formatExecutionMessage(event.error_detail)}</span>
                        </div>
                      )}

                      {!event.error_detail && event.warning_detail && (
                        <div className="text-xs text-amber-800 bg-amber-100 dark:text-amber-300 dark:bg-amber-950/30 p-2 rounded mt-2 flex items-start gap-1">
                          <AlertCircle className="h-3 w-3 shrink-0 mt-0.5" />
                          <span>{event.warning_detail}</span>
                        </div>
                      )}

                      {isApplied && (
                        <div className="mt-3 flex justify-end">
                          <Button 
                            variant="outline" 
                            size="sm" 
                            className="h-7 text-xs gap-1"
                            onClick={() => handleRollbackClick(event.id)}
                          >
                            <Undo2 className="h-3 w-3" />
                            Undo change
                          </Button>
                        </div>
                      )}

                      {isScheduled && (
                        <div className="mt-3 flex justify-end">
                          <Button 
                            variant="outline" 
                            size="sm" 
                            className="h-7 text-xs gap-1 text-destructive hover:text-destructive hover:bg-destructive/10"
                            onClick={() => handleCancelClick(event.id)}
                            disabled={cancellingId === event.id}
                          >
                            {cancellingId === event.id ? (
                              <Loader2 className="h-3 w-3 animate-spin" />
                            ) : (
                              <XCircle className="h-3 w-3" />
                            )}
                            Cancel scheduled publish
                          </Button>
                        </div>
                      )}
                    </div>
                  </div>
                )
              })}
            </div>
          </ScrollArea>
        )}
      </CardContent>

      <RollbackDialog 
        projectId={projectId}
        executionId={rollbackExecutionId}
        open={rollbackOpen}
        onOpenChange={setRollbackOpen}
        onSuccess={handleRollbackSuccess}
      />
    </Card>
  )
}
