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
    manual_only?: boolean
    support_mode?: "manual_only" | "auto_supported"
    count?: number
    display_count?: number
    summary?: string
    items?: Array<{
      img_src?: string | null
      link_href?: string | null
      anchor_text?: string | null
      context_text?: string | null
      img_alt?: string | null
      suggested_alt?: string | null
      image_index?: number
    }>
    faq_candidates?: Array<{
      question?: string
      answer?: string
      evidence_excerpt?: string
    }>
    jsonld?: Record<string, unknown>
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

  const altTextItems = action.payload?.items ?? []
  const isAltTextRecommendation = action.type === "ADD_ALT_TEXT" && altTextItems.length > 0
  const hiddenAltItems = Math.max((action.payload?.count ?? altTextItems.length) - altTextItems.length, 0)
  const faqCandidates = action.payload?.faq_candidates ?? []
  const isFaqSchemaRecommendation =
    action.type === "ADD_FAQ_SCHEMA" && faqCandidates.length > 0 && !!action.payload?.jsonld

  return (
    <>
      <div className="fixed inset-0 bg-black/50 z-40 transition-opacity" onClick={onClose} />

      <div className="fixed right-0 top-0 bottom-0 w-full max-w-lg bg-background border-l border-border shadow-lg z-50 overflow-y-auto animate-slide-in-right">
        <div className="sticky top-0 bg-background border-b border-border p-6 flex items-center justify-between">
          <div>
            <h2 className="text-xl font-bold">Change details</h2>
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

        <div className="p-6 space-y-6">
          <div className="grid grid-cols-2 gap-4">
            <Card>
              <CardHeader className="pb-2">
                <CardTitle className="text-xs font-medium text-muted-foreground uppercase">Status</CardTitle>
              </CardHeader>
              <CardContent>
                <StatusBadge status={action.status} />
              </CardContent>
            </Card>

            <Card>
              <CardHeader className="pb-2">
                <CardTitle className="text-xs font-medium text-muted-foreground uppercase">Priority Score</CardTitle>
              </CardHeader>
              <CardContent>
                <div className="text-2xl font-bold font-data">{action.priority_score}</div>
              </CardContent>
            </Card>
          </div>

          <div>
            <label className="text-sm font-medium text-muted-foreground uppercase">URL</label>
            <p className="mt-2 p-3 bg-muted rounded-lg font-mono text-sm break-all">{action.url}</p>
          </div>

          <div>
            <label className="text-sm font-medium text-muted-foreground uppercase">Internal page reference</label>
            <p className="mt-2 p-3 bg-muted rounded-lg font-mono text-sm text-muted-foreground">{action.page_id}</p>
          </div>

          {action.gsc_metrics && (
            <div>
              <label className="text-sm font-medium text-muted-foreground uppercase">GSC Metrics</label>
              <div className="mt-2 grid grid-cols-3 gap-2">
                <Card>
                  <CardHeader className="pb-2">
                    <CardTitle className="text-xs text-muted-foreground">Clicks</CardTitle>
                  </CardHeader>
                  <CardContent>
                    <div className="text-lg font-bold font-data">{action.gsc_metrics.clicks ?? "\u2014"}</div>
                  </CardContent>
                </Card>
                <Card>
                  <CardHeader className="pb-2">
                    <CardTitle className="text-xs text-muted-foreground">Impressions</CardTitle>
                  </CardHeader>
                  <CardContent>
                    <div className="text-lg font-bold font-data">{action.gsc_metrics.impressions ?? "\u2014"}</div>
                  </CardContent>
                </Card>
                <Card>
                  <CardHeader className="pb-2">
                    <CardTitle className="text-xs text-muted-foreground">Position</CardTitle>
                  </CardHeader>
                  <CardContent>
                    <div className="text-lg font-bold font-data">
                      {typeof action.gsc_metrics.position === "number" ? action.gsc_metrics.position.toFixed(1) : "\u2014"}
                    </div>
                  </CardContent>
                </Card>
              </div>
            </div>
          )}

          {action.rationale && (
            <div>
              <label className="text-sm font-medium text-muted-foreground uppercase">Rationale</label>
              <p className="mt-2 p-3 bg-muted rounded-lg text-sm leading-relaxed">{action.rationale}</p>
            </div>
          )}

          {action.source === "geo_analyzer" && action.geo_score_context ? (
            <div>
              <label className="text-sm font-medium text-muted-foreground uppercase">GEO Context</label>
              <div className="mt-2 rounded-lg border border-amber-200 bg-amber-50/40 p-3 dark:border-amber-900 dark:bg-amber-950/20">
                <p className="text-xs text-muted-foreground">
                  Driver: <span className="font-mono">{action.geo_score_context.score_key}</span>
                </p>
                <p className="text-xs text-muted-foreground mt-1">
                  Current: <span className="font-data tabular-nums">{Math.round((action.geo_score_context.score_value ?? 0) * 100)}%</span>{" "}
                  - Threshold: <span className="font-data tabular-nums">{Math.round((action.geo_score_context.threshold ?? 0) * 100)}%</span>
                </p>
                <p className="text-xs text-muted-foreground mt-1">
                  GEO Total: <span className="font-data tabular-nums">{action.geo_score_context.geo_total ?? 0}/100</span>
                </p>
              </div>
            </div>
          ) : null}

          {isAltTextRecommendation && action.payload ? (
            <div className="space-y-3">
              <label className="text-sm font-medium text-muted-foreground uppercase">Alt Text Review</label>
              <div className="rounded-lg border border-border bg-muted/20 p-3 space-y-3">
                <div className="flex flex-wrap items-center gap-2">
                  <StatusBadge status={action.payload.manual_only ? "PROPOSED" : "APPROVED"} />
                  <span className="text-xs text-muted-foreground">
                    {action.payload.manual_only ? "Manual update required" : "One-click publishing is available on supported CMSs"}
                  </span>
                </div>
                {action.payload.summary ? <p className="text-sm text-muted-foreground leading-relaxed">{action.payload.summary}</p> : null}
                <div className="space-y-2">
                  {altTextItems.map((item, index) => (
                    <div key={`${item.image_index ?? index}-${item.img_src ?? index}`} className="rounded-md border border-border bg-background p-3">
                      <div className="flex items-center justify-between gap-2">
                        <p className="text-xs font-medium uppercase text-muted-foreground">
                          Image #{typeof item.image_index === "number" ? item.image_index + 1 : index + 1}
                        </p>
                        {item.suggested_alt ? (
                          <span className="text-[10px] font-semibold uppercase tracking-wide text-green-600">Suggestion available</span>
                        ) : (
                          <span className="text-[10px] font-semibold uppercase tracking-wide text-amber-600">Manual wording needed</span>
                        )}
                      </div>
                      <div className="mt-2 space-y-1 text-xs leading-relaxed">
                        {item.img_src ? <p><span className="font-medium text-muted-foreground">Image:</span> <span className="font-mono break-all">{item.img_src}</span></p> : null}
                        {item.link_href ? <p><span className="font-medium text-muted-foreground">Link:</span> <span className="font-mono break-all">{item.link_href}</span></p> : null}
                        <p><span className="font-medium text-muted-foreground">Current alt:</span> {item.img_alt || "Empty"}</p>
                        {item.anchor_text ? <p><span className="font-medium text-muted-foreground">Anchor text:</span> {item.anchor_text}</p> : null}
                        {item.context_text ? <p><span className="font-medium text-muted-foreground">Context:</span> {item.context_text}</p> : null}
                        {item.suggested_alt ? <p><span className="font-medium text-muted-foreground">Suggested alt:</span> {item.suggested_alt}</p> : null}
                      </div>
                    </div>
                  ))}
                </div>
                {hiddenAltItems > 0 ? <p className="text-xs text-muted-foreground">And {hiddenAltItems} more affected image{hiddenAltItems > 1 ? "s" : ""}.</p> : null}
              </div>
            </div>
          ) : null}

          {isFaqSchemaRecommendation && action.payload ? (
            <div className="space-y-3">
              <label className="text-sm font-medium text-muted-foreground uppercase">FAQ Draft</label>
              <div className="rounded-lg border border-border bg-muted/20 p-3 space-y-3">
                <div className="flex flex-wrap items-center gap-2">
                  <StatusBadge status="PROPOSED" />
                  <span className="text-xs text-muted-foreground">Manual update required</span>
                </div>
                {action.payload.summary ? <p className="text-sm text-muted-foreground leading-relaxed">{action.payload.summary}</p> : null}
                <div className="space-y-2">
                  {faqCandidates.map((item, index) => (
                    <div key={`${index}-${item.question ?? "faq"}`} className="rounded-md border border-border bg-background p-3">
                      <p className="text-xs font-medium uppercase text-muted-foreground">FAQ #{index + 1}</p>
                      <div className="mt-2 space-y-2 text-xs leading-relaxed">
                        <p><span className="font-medium text-muted-foreground">Question:</span> {item.question}</p>
                        <p><span className="font-medium text-muted-foreground">Answer:</span> {item.answer}</p>
                        {item.evidence_excerpt ? <p><span className="font-medium text-muted-foreground">Evidence:</span> {item.evidence_excerpt}</p> : null}
                      </div>
                    </div>
                  ))}
                </div>
                {action.payload.jsonld ? (
                  <div className="space-y-2">
                    <p className="text-xs font-medium uppercase text-muted-foreground">Structured data preview</p>
                    <pre className="overflow-x-auto rounded-md border border-border bg-background p-3 text-xs leading-relaxed text-green-700 dark:text-green-400">
                      {JSON.stringify(action.payload.jsonld, null, 2)}
                    </pre>
                  </div>
                ) : null}
              </div>
            </div>
          ) : null}

          {action.payload && !isAltTextRecommendation && !isFaqSchemaRecommendation && (action.payload.current || action.payload.proposed) && (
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

          <div className="flex gap-3 pt-4 border-t border-border">
            {action.status === "PROPOSED" && (
              <>
                <Button onClick={() => onApprove?.(action.id)} className="flex-1" disabled={!onApprove || isProcessing}>
                  {isProcessing ? <Loader2 className="h-4 w-4 animate-spin mr-2" /> : null}
                  Approve
                </Button>
                <Button onClick={() => onReject?.(action.id)} variant="outline" className="flex-1" disabled={!onReject || isProcessing}>
                  Reject
                </Button>
              </>
            )}
            {action.status !== "PROPOSED" && (
              <p className="text-xs text-muted-foreground py-2">Action is {action.status.toLowerCase()}</p>
            )}
          </div>
        </div>
      </div>
    </>
  )
}

