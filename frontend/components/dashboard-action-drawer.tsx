"use client"

import { useEffect, useCallback } from "react"
import { Button } from "@/components/ui/button"
import { Card, CardContent, CardHeader, CardTitle } from "@/components/ui/card"
import { X, Loader2, ArrowRight } from "lucide-react"
import { StatusBadge } from "@/components/ui/status-badge"
import { formatActionType } from "@/lib/constants"

interface Action {
  id: string
  page_id: string
  url: string
  type: string
  status: "PROPOSED" | "APPROVED" | "REJECTED" | "APPLIED"
  priority_score: number
  gsc_metrics?: {
    clicks?: number
    impressions?: number
    position?: number
  }
  updated_at: string
  created_at: string
  rationale?: string
  source?: string
  geo_score_context?: {
    score_key: string
    score_value: number
    threshold: number
    geo_total: number
  }
  payload?: {
    current?: string
    proposed?: string
  }
}

interface ActionDrawerProps {
  action: Action | null
  isOpen: boolean
  onClose: () => void
  onApprove?: (actionId: string) => void
  onReject?: (actionId: string) => void
  isProcessing?: boolean
}

export function DashboardActionDrawer({
  action,
  isOpen,
  onClose,
  onApprove,
  onReject,
  isProcessing = false,
}: ActionDrawerProps) {
  const handleEscape = useCallback(
    (e: KeyboardEvent) => {
      if (e.key === "Escape") onClose()
    },
    [onClose],
  )

  useEffect(() => {
    if (isOpen) {
      document.addEventListener("keydown", handleEscape)
      return () => document.removeEventListener("keydown", handleEscape)
    }
  }, [isOpen, handleEscape])

  if (!isOpen || !action) return null

  return (
    <>
      {/* Overlay */}
      <div
        className="fixed inset-0 bg-black/50 z-40 transition-opacity"
        onClick={onClose}
      />

      {/* Drawer */}
      <div className="fixed right-0 top-0 bottom-0 w-full max-w-lg bg-background border-l border-border shadow-lg z-50 overflow-y-auto animate-slide-in-right">
        {/* Header */}
        <div className="sticky top-0 bg-background border-b border-border p-6 flex items-center justify-between">
          <div>
            <h2 className="text-xl font-bold">Action Details</h2>
            <p className="text-sm text-muted-foreground mt-1">{formatActionType(action.type)}</p>
          </div>
          <button
            onClick={onClose}
            className="p-2 hover:bg-muted rounded-lg transition-colors"
            aria-label="Close action drawer"
          >
            <X className="h-5 w-5" />
          </button>
        </div>

        {/* Content */}
        <div className="p-6 space-y-6">
          {/* Status and Priority */}
          <div className="grid grid-cols-2 gap-4">
            <Card>
              <CardHeader className="pb-2">
                <CardTitle className="text-xs font-medium text-muted-foreground uppercase">
                  Status
                </CardTitle>
              </CardHeader>
              <CardContent>
                <StatusBadge status={action.status} />
              </CardContent>
            </Card>

            <Card>
              <CardHeader className="pb-2">
                <CardTitle className="text-xs font-medium text-muted-foreground uppercase">
                  Priority Score
                </CardTitle>
              </CardHeader>
              <CardContent>
                <div className="text-2xl font-bold font-data">{action.priority_score}</div>
              </CardContent>
            </Card>
          </div>

          {/* URL */}
          <div>
            <label className="text-sm font-medium text-muted-foreground uppercase">URL</label>
            <p className="mt-2 p-3 bg-muted rounded-lg font-mono text-sm break-all">
              {action.url}
            </p>
          </div>

          {/* Page ID */}
          <div>
            <label className="text-sm font-medium text-muted-foreground uppercase">Page ID</label>
            <p className="mt-2 p-3 bg-muted rounded-lg font-mono text-sm text-muted-foreground">
              {action.page_id}
            </p>
          </div>

          {/* GSC Metrics */}
          {action.gsc_metrics && (
            <div>
              <label className="text-sm font-medium text-muted-foreground uppercase">
                GSC Metrics
              </label>
              <div className="mt-2 grid grid-cols-3 gap-2">
                <Card>
                  <CardHeader className="pb-2">
                    <CardTitle className="text-xs text-muted-foreground">Clicks</CardTitle>
                  </CardHeader>
                  <CardContent>
                    <div className="text-lg font-bold font-data">
                      {action.gsc_metrics.clicks ?? "\u2014"}
                    </div>
                  </CardContent>
                </Card>
                <Card>
                  <CardHeader className="pb-2">
                    <CardTitle className="text-xs text-muted-foreground">Impressions</CardTitle>
                  </CardHeader>
                  <CardContent>
                    <div className="text-lg font-bold font-data">
                      {action.gsc_metrics.impressions ?? "\u2014"}
                    </div>
                  </CardContent>
                </Card>
                <Card>
                  <CardHeader className="pb-2">
                    <CardTitle className="text-xs text-muted-foreground">Position</CardTitle>
                  </CardHeader>
                  <CardContent>
                    <div className="text-lg font-bold font-data">
                      {typeof action.gsc_metrics.position === "number"
                        ? action.gsc_metrics.position.toFixed(1)
                        : "\u2014"}
                    </div>
                  </CardContent>
                </Card>
              </div>
            </div>
          )}

          {/* Rationale */}
          {action.rationale && (
            <div>
              <label className="text-sm font-medium text-muted-foreground uppercase">
                Rationale
              </label>
              <p className="mt-2 p-3 bg-muted rounded-lg text-sm leading-relaxed">
                {action.rationale}
              </p>
            </div>
          )}

          {/* GEO context */}
          {action.source === "geo_analyzer" && action.geo_score_context ? (
            <div>
              <label className="text-sm font-medium text-muted-foreground uppercase">GEO Context</label>
              <div className="mt-2 rounded-lg border border-amber-200 bg-amber-50/40 p-3 dark:border-amber-900 dark:bg-amber-950/20">
                <p className="text-xs text-muted-foreground">
                  Driver: <span className="font-mono">{action.geo_score_context.score_key}</span>
                </p>
                <p className="text-xs text-muted-foreground mt-1">
                  Current: <span className="font-data tabular-nums">{Math.round((action.geo_score_context.score_value ?? 0) * 100)}%</span>
                  {" "}· Threshold: <span className="font-data tabular-nums">{Math.round((action.geo_score_context.threshold ?? 0) * 100)}%</span>
                </p>
                <p className="text-xs text-muted-foreground mt-1">
                  GEO Total: <span className="font-data tabular-nums">{action.geo_score_context.geo_total ?? 0}/100</span>
                </p>
              </div>
            </div>
          ) : null}

          {/* Current vs Proposed */}
          {action.payload && (action.payload.current || action.payload.proposed) && (
            <div className="space-y-3">
              <label className="text-sm font-medium text-muted-foreground uppercase">Changes</label>
              {action.payload.current && action.payload.proposed ? (
                <div className="rounded-lg border border-border overflow-hidden">
                  <div className="bg-red-500/5 border-b border-border p-3">
                    <div className="flex items-center gap-2 mb-1.5">
                      <span className="text-[10px] font-bold uppercase tracking-wider text-red-600 bg-red-500/10 px-1.5 py-0.5 rounded">Current</span>
                    </div>
                    <p className="text-xs font-mono text-red-700 dark:text-red-400 whitespace-pre-wrap break-all leading-relaxed">
                      {action.payload.current}
                    </p>
                  </div>
                  <div className="flex items-center justify-center py-1 bg-muted/30">
                    <ArrowRight className="h-3 w-3 text-muted-foreground" />
                  </div>
                  <div className="bg-green-500/5 p-3">
                    <div className="flex items-center gap-2 mb-1.5">
                      <span className="text-[10px] font-bold uppercase tracking-wider text-green-600 bg-green-500/10 px-1.5 py-0.5 rounded">Proposed</span>
                    </div>
                    <p className="text-xs font-mono text-green-700 dark:text-green-400 whitespace-pre-wrap break-all leading-relaxed">
                      {action.payload.proposed}
                    </p>
                  </div>
                </div>
              ) : (
                <div className="rounded-lg border border-primary/20 bg-primary/5 p-3">
                  <div className="flex items-center gap-2 mb-1.5">
                    <span className="text-[10px] font-bold uppercase tracking-wider text-primary bg-primary/10 px-1.5 py-0.5 rounded">
                      {action.payload.proposed ? "Proposed" : "Current"}
                    </span>
                  </div>
                  <p className="text-xs font-mono whitespace-pre-wrap break-all leading-relaxed">
                    {action.payload.proposed || action.payload.current}
                  </p>
                </div>
              )}
            </div>
          )}

          {/* Timestamps */}
          <div className="grid grid-cols-2 gap-4 text-xs text-muted-foreground">
            <div>
              <p className="font-medium uppercase mb-1">Created</p>
              <p>{new Date(action.created_at).toLocaleString()}</p>
            </div>
            <div>
              <p className="font-medium uppercase mb-1">Updated</p>
              <p>{new Date(action.updated_at).toLocaleString()}</p>
            </div>
          </div>

          {/* Actions */}
          <div className="flex gap-3 pt-4 border-t border-border">
            {action.status === "PROPOSED" && (
              <>
                <Button
                  onClick={() => onApprove?.(action.id)}
                  className="flex-1"
                  disabled={!onApprove || isProcessing}
                >
                  {isProcessing ? <Loader2 className="h-4 w-4 animate-spin mr-2" /> : null}
                  Approve
                </Button>
                <Button
                  onClick={() => onReject?.(action.id)}
                  variant="outline"
                  className="flex-1"
                  disabled={!onReject || isProcessing}
                >
                  Reject
                </Button>
              </>
            )}
            {action.status !== "PROPOSED" && (
              <p className="text-xs text-muted-foreground py-2">
                Action is {action.status.toLowerCase()}
              </p>
            )}
          </div>
        </div>
      </div>
    </>
  )
}
