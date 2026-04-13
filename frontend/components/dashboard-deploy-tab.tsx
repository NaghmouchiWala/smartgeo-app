"use client"

import { useCallback, useEffect, useMemo, useState } from "react"
import { useActionSelection } from "@/hooks/use-action-selection"
import { Checkbox } from "@/components/ui/checkbox"
import { Card, CardContent, CardDescription, CardHeader, CardTitle } from "@/components/ui/card"
import { Badge } from "@/components/ui/badge"
import { Button } from "@/components/ui/button"
import { Skeleton } from "@/components/ui/skeleton"
import { AppEmptyState } from "@/components/empty-state"
import { fetchJSON } from "@/lib/api-client"
import { formatActionType } from "@/lib/constants"
import { getCmsStatus } from "@/lib/connections-api"
import type { CmsStatusResponse } from "@/lib/connections-types"
import { applyActions, scheduleActions } from "@/lib/executions-api"
import { ExecuteActionsDialog } from "./execute-actions-dialog"
import { ExecutionTimeline } from "./execution-timeline"
import { StatusBadge } from "@/components/ui/status-badge"
import {
  Rocket,
  CheckCircle2,
  CircleDot,
  ShoppingBag,
  Store,
  Package,
  Layers,
  Globe,
  Plug,
  AlertCircle,
  Info,
} from "lucide-react"

interface Action {
  id: string
  page_id: string
  url: string
  cms_resource_type?: string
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
  payload?: {
    current?: string
    proposed?: string
    manual_only?: boolean
    support_mode?: "manual_only" | "auto_supported"
    count?: number
    display_count?: number
    summary?: string
    faq_candidates?: Array<{
      question?: string
      answer?: string
      evidence_excerpt?: string
    }>
    jsonld?: Record<string, unknown>
  }
}

interface ActionsResponse {
  items: Action[]
  total?: number
}

const PLATFORM_META: Record<string, { label: string; icon: typeof ShoppingBag; color: string }> = {
  wordpress: { label: "WordPress", icon: Globe, color: "bg-blue-600" },
  shopify: { label: "Shopify", icon: ShoppingBag, color: "bg-green-600" },
  woocommerce: { label: "WooCommerce", icon: Store, color: "bg-purple-600" },
  prestashop: { label: "PrestaShop", icon: Package, color: "bg-blue-600" },
  magento: { label: "Magento", icon: Layers, color: "bg-orange-600" },
}

const MANUAL_PLATFORMS = [
  { id: "shopify", label: "Shopify", icon: ShoppingBag, color: "bg-green-600" },
  { id: "woocommerce", label: "WooCommerce", icon: Store, color: "bg-purple-600" },
  { id: "prestashop", label: "PrestaShop", icon: Package, color: "bg-blue-600" },
  { id: "magento", label: "Magento", icon: Layers, color: "bg-orange-600" },
]

const POTENTIALLY_DEPLOYABLE_ACTION_TYPES = new Set([
  "ADD_FAQ_SCHEMA",
  "UPDATE_TITLE",
  "ADD_H1",
  "UPDATE_META_DESCRIPTION",
  "ADD_ALT_TEXT",
])

export function DashboardDeployTab({
  projectId,
  refreshTrigger = 0,
}: {
  projectId: string
  refreshTrigger?: number
}) {
  const [approvedActions, setApprovedActions] = useState<Action[]>([])
  const [loading, setLoading] = useState(true)
  const [error, setError] = useState<string | null>(null)
  const [selectedPlatform, setSelectedPlatform] = useState<string | null>(null)
  const [cmsStatus, setCmsStatus] = useState<CmsStatusResponse | null>(null)
  const [cmsLoading, setCmsLoading] = useState(true)
  
  const [executeDialogOpen, setExecuteDialogOpen] = useState(false)
  const [reviewActionIds, setReviewActionIds] = useState<string[]>([])
  const [timelineRefresh, setTimelineRefresh] = useState(0)

  // Fetch real CMS connection status
  useEffect(() => {
    const loadCmsStatus = async () => {
      try {
        setCmsLoading(true)
        const res = await getCmsStatus(projectId)
        if (res.data) {
          setCmsStatus(res.data)
          // Auto-select the connected platform
          if (res.data.status === "CONNECTED" && res.data.cms_type) {
            setSelectedPlatform(res.data.cms_type)
          }
        }
      } catch {
        // CMS status fetch failed â€” not critical, fall back to manual selection
      } finally {
        setCmsLoading(false)
      }
    }
    void loadCmsStatus()
  }, [projectId, refreshTrigger])

  const loadApproved = useCallback(async () => {
    try {
      setLoading(true)
      setError(null)
      const res = await fetchJSON<ActionsResponse>("/actions/prioritized", {
        project_id: projectId,
        status: "APPROVED",
        limit: 2000,
        offset: 0,
      })
      if (res.error) throw new Error(res.error)
      setApprovedActions(res.data?.items || [])
    } catch (err) {
      setError(err instanceof Error ? err.message : "Failed to load actions")
    } finally {
      setLoading(false)
    }
  }, [projectId])

  useEffect(() => {
    void loadApproved()
  }, [loadApproved, refreshTrigger])

  const isCmsConnected = cmsStatus?.status === "CONNECTED"
  const faqCompanionReady = Boolean(
    isCmsConnected
      && cmsStatus?.cms_type === "wordpress"
      && cmsStatus?.companion_installed
      && cmsStatus?.companion_compatible
      && (cmsStatus?.companion_capabilities || []).includes("companion_faq_render")
      && (cmsStatus?.companion_capabilities || []).includes("companion_jsonld_render"),
  )

  const hasDeployableFaqPayload = useCallback((action: Action) => {
    const faqCandidates = action.payload?.faq_candidates
    const jsonld = action.payload?.jsonld
    return Array.isArray(faqCandidates)
      && faqCandidates.length >= 3
      && faqCandidates.length <= 5
      && typeof jsonld === "object"
      && jsonld !== null
      && Object.keys(jsonld).length > 0
  }, [])

  const isActionDeployable = useCallback(
    (action: Action) => {
      if (!POTENTIALLY_DEPLOYABLE_ACTION_TYPES.has(action.type)) {
        return false
      }
      if (action.type === "UPDATE_META_DESCRIPTION" && action.cms_resource_type === "product") {
        return false
      }
      if (action.type === "ADD_FAQ_SCHEMA") {
        return faqCompanionReady && hasDeployableFaqPayload(action)
      }
      return action.payload?.manual_only !== true && action.payload?.support_mode !== "manual_only"
    },
    [faqCompanionReady, hasDeployableFaqPayload],
  )
  const deployableActions = useMemo(
    () => approvedActions.filter((action) => isActionDeployable(action)),
    [approvedActions, isActionDeployable],
  )
  const manualOnlyActions = useMemo(
    () => approvedActions.filter((action) => !isActionDeployable(action)),
    [approvedActions, isActionDeployable],
  )

  // ── Per-action selection (extracted hook) ──────────────────────
  const {
    selectedIds,
    selectedIdArray: selectedActionIds,
    toggleAction,
    toggleAll: toggleAllActions,
    allSelected,
  } = useActionSelection(deployableActions)

  const platformLabel = useMemo(() => {
    if (isCmsConnected && cmsStatus?.cms_type) {
      return PLATFORM_META[cmsStatus.cms_type]?.label ?? cmsStatus.cms_type
    }
    if (selectedPlatform) {
      return PLATFORM_META[selectedPlatform]?.label ?? selectedPlatform
    }
    return ""
  }, [isCmsConnected, cmsStatus, selectedPlatform])


  // â”€â”€ Summaries derived from SELECTED actions, not all deployable â”€â”€
  const selectedActions = useMemo(
    () => deployableActions.filter(a => selectedIds.has(a.id)),
    [deployableActions, selectedIds],
  )

  // Group selected actions by type for summary
  const actionsByType = useMemo(() => {
    const groups: Record<string, number> = {}
    for (const action of selectedActions) {
      const label = formatActionType(action.type)
      groups[label] = (groups[label] || 0) + 1
    }
    return Object.entries(groups).sort(([, a], [, b]) => b - a)
  }, [selectedActions])

  const uniquePages = useMemo(
    () => new Set(selectedActions.map((a) => a.url)).size,
    [selectedActions],
  )

  const canDeploy = Boolean(isCmsConnected && selectedPlatform && selectedIds.size > 0)

  const openExecuteReview = useCallback(() => {
    if (!canDeploy) return
    setReviewActionIds(selectedActionIds)
    setExecuteDialogOpen(true)
  }, [canDeploy, selectedActionIds])

  const handleExecute = async (ids: string[]) => {
    if (!isCmsConnected || !selectedPlatform || ids.length === 0) return
    await applyActions(projectId, ids)
    setTimelineRefresh(prev => prev + 1)
    await loadApproved() // Refresh approved list (they should be gone now)
  }

  const handleSchedule = async (ids: string[], date: string) => {
    if (!isCmsConnected || !selectedPlatform || ids.length === 0) return
    await scheduleActions(projectId, ids, date)
    setTimelineRefresh(prev => prev + 1)
    await loadApproved()
  }

  if (error) {
    return (
      <div className="p-6">
        <div className="rounded-lg border border-destructive/20 bg-destructive/10 p-8">
          <p className="font-medium text-destructive">Error: {error}</p>
        </div>
      </div>
    )
  }

  return (
    <div className="space-y-6 p-6">
      <div className="grid grid-cols-1 lg:grid-cols-3 gap-6">
        <div className="lg:col-span-2 space-y-6">
          {/* â”€â”€ Platform / CMS connection card â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€ */}
          {cmsLoading ? (
            <Card>
              <CardHeader>
                <CardTitle className="text-base">Platform</CardTitle>
              </CardHeader>
              <CardContent>
                <Skeleton className="h-20 w-full rounded-lg" />
              </CardContent>
            </Card>
          ) : isCmsConnected ? (
            <Card className="border-green-200 dark:border-green-900">
              <CardHeader className="pb-3">
                <CardTitle className="flex items-center gap-2 text-base">
                  <Plug className="h-4 w-4 text-green-600" />
                  CMS connected
                </CardTitle>
              </CardHeader>
              <CardContent>
                <div className="flex items-center gap-4">
                  {(() => {
                    const meta = PLATFORM_META[cmsStatus?.cms_type ?? ""] ?? PLATFORM_META.wordpress
                    const Icon = meta.icon
                    return (
                      <div className={`flex h-12 w-12 items-center justify-center rounded-lg text-white ${meta.color}`}>
                        <Icon className="h-6 w-6" />
                      </div>
                    )
                  })()}
                  <div>
                    <p className="font-medium text-foreground">{platformLabel}</p>
                    {cmsStatus?.base_url && (
                      <p className="text-xs text-muted-foreground">{cmsStatus.base_url.replace(/^https?:\/\//, "")}</p>
                    )}
                    {cmsStatus?.last_sync_at && (
                      <p className="mt-0.5 text-xs text-muted-foreground">
                        Last synced {new Date(cmsStatus.last_sync_at).toLocaleDateString()}
                      </p>
                    )}
                  </div>
                  <Badge variant="outline" className="ml-auto text-green-600 border-green-200">
                    Connected
                  </Badge>
                </div>
              </CardContent>
            </Card>
          ) : (
            <Card className="border-amber-200 dark:border-amber-900">
              <CardHeader className="pb-3">
                <CardTitle className="flex items-center gap-2 text-base">
                  <AlertCircle className="h-4 w-4 text-amber-500" />
                  No CMS connected
                </CardTitle>
                <CardDescription>
                  Connect your CMS in the <strong>Settings</strong> tab to publish, schedule, or revert changes.
                  Platform selection below is informational until a CMS is connected.
                </CardDescription>
              </CardHeader>
              <CardContent>
                <div className="grid grid-cols-2 gap-3 sm:grid-cols-4">
                  {MANUAL_PLATFORMS.map((platform) => {
                    const isSelected = selectedPlatform === platform.id
                    const Icon = platform.icon
                    return (
                      <button
                        key={platform.id}
                        onClick={() => setSelectedPlatform(platform.id)}
                        className={`flex flex-col items-center gap-2.5 rounded-lg border-2 p-4 transition-all ${
                          isSelected
                            ? "border-primary bg-primary/5"
                            : "border-border hover:border-border/80 hover:bg-muted/50"
                        }`}
                      >
                        <div
                          className={`flex h-10 w-10 items-center justify-center rounded-lg text-sm font-bold text-white ${platform.color}`}
                        >
                          <Icon className="h-5 w-5" />
                        </div>
                        <span className="text-sm font-medium">{platform.label}</span>
                      </button>
                    )
                  })}
                </div>
              </CardContent>
            </Card>
          )}

          {/* â”€â”€ Approved actions list â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€ */}
          <Card>
            <CardHeader className="pb-3 flex flex-row items-center justify-between">
              <div>
                <CardTitle className="text-base">Approved changes</CardTitle>
                <CardDescription>
                  {loading
                    ? "Loading..."
                    : selectedIds.size === deployableActions.length
                      ? `${deployableActions.length} change${deployableActions.length !== 1 ? "s" : ""} ready to publish`
                      : `${selectedIds.size} of ${deployableActions.length} selected`}
                </CardDescription>
              </div>
              <Button 
                size="sm" 
                className="gap-2" 
                disabled={!canDeploy} 
                onClick={openExecuteReview}
              >
                <Rocket className="h-4 w-4" />
                Review & publish
              </Button>
            </CardHeader>
            <CardContent>
              {loading ? (
                <div className="space-y-3">
                  {[...Array(4)].map((_, index) => (
                    <Skeleton key={index} className="h-14 w-full rounded-lg" />
                  ))}
                </div>
              ) : approvedActions.length === 0 ? (
                <AppEmptyState
                  icon={Rocket}
                  title="No approved changes to publish"
                  description="Approve changes in the Actions tab, then publish them here."
                />
              ) : (
                <div className="space-y-4">
                  {approvedActions.some((action) => action.type === "ADD_FAQ_SCHEMA") && !faqCompanionReady && (
                    <div className="rounded-md border border-amber-200 bg-amber-50 p-3 text-sm text-amber-800">
                      FAQ actions are approved, but they still need manual publishing until a compatible SmartGEO Companion is installed.
                    </div>
                  )}
                  {/* â”€â”€ Meta description plugin notice â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€ */}
                  {isCmsConnected && approvedActions.some((a) => a.type === "UPDATE_META_DESCRIPTION") && (
                    <div className="flex gap-2.5 rounded-md border border-blue-200 bg-blue-50 p-3 text-xs text-blue-800 dark:border-blue-900 dark:bg-blue-950/30 dark:text-blue-200">
                      <Info className="mt-0.5 h-4 w-4 shrink-0 text-blue-500" />
                      <div>
                        <p className="font-medium">Meta description publishing depends on page type</p>
                        <p className="mt-0.5 text-blue-700 dark:text-blue-300">
                          On <strong>pages and posts</strong>, meta descriptions publish automatically via the excerpt field.{" "}
                          On <strong>WooCommerce products</strong>, SmartGEO currently blocks one-click meta description publishing
                          to avoid overwriting the visible short description. Review product meta description changes manually.
                        </p>
                      </div>
                    </div>
                  )}
                  {deployableActions.length > 0 ? (
                    <div className="space-y-2">
                      <div className="flex items-center gap-2 pb-1 border-b border-border mb-2">
                        <Checkbox
                          id="select-all-actions"
                          checked={allSelected}
                          onCheckedChange={toggleAllActions}
                        />
                        <label htmlFor="select-all-actions" className="text-xs font-medium text-muted-foreground cursor-pointer">
                          {selectedIds.size === deployableActions.length ? "Deselect all" : "Select all"}
                        </label>
                        {selectedIds.size > 0 && selectedIds.size < deployableActions.length && (
                          <span className="text-xs text-muted-foreground">({selectedIds.size} selected)</span>
                        )}
                      </div>
                      {deployableActions.map((action) => (
                    (() => {
                      const rawClicks = action.gsc_metrics?.clicks
                      const safeClicks = typeof rawClicks === "number" && Number.isFinite(rawClicks) ? rawClicks : null

                      return (
                        <div key={action.id} className={`flex items-center gap-4 rounded-lg border p-3 transition-colors ${
                          selectedIds.has(action.id) ? "border-border bg-background" : "border-border/50 bg-muted/30 opacity-60"
                        }`}>
                          <Checkbox
                            id={`action-${action.id}`}
                            checked={selectedIds.has(action.id)}
                            onCheckedChange={() => toggleAction(action.id)}
                          />
                          <div className="flex h-9 w-9 shrink-0 items-center justify-center rounded-lg bg-primary/10 font-data text-sm font-bold tabular-nums text-primary">
                            {Math.round(action.priority_score)}
                          </div>
                          <div className="min-w-0 flex-1">
                            <div className="mb-0.5 flex flex-wrap items-center gap-2">
                              <Badge variant="outline" className="text-xs">
                                {formatActionType(action.type)}
                              </Badge>
                              <StatusBadge status="APPROVED" className="text-xs" />
                              {action.type === "UPDATE_META_DESCRIPTION" && action.cms_resource_type === "product" && (
                                <Badge variant="secondary" className="gap-1 text-xs text-blue-600 border-blue-200 bg-blue-50 dark:text-blue-300 dark:bg-blue-950/30">
                                  <Info className="h-3 w-3" />
                                  Review product support
                                </Badge>
                              )}
                            </div>
                            <p className="truncate font-mono text-xs text-muted-foreground">
                              {action.url.replace(/^https?:\/\//, "")}
                            </p>
                          </div>
                          <div className="hidden shrink-0 text-right text-xs text-muted-foreground sm:block">
                            {safeClicks !== null && <p><span className="font-data tabular-nums">{safeClicks.toLocaleString()}</span> clicks</p>}
                          </div>
                        </div>
                      )
                    })()
                      ))}
                    </div>
                  ) : (
                    <div className="rounded-lg border border-dashed border-border p-4 text-sm text-muted-foreground">
                      All approved changes still need manual work. No one-click publishing is available yet.
                    </div>
                  )}

                  {manualOnlyActions.length > 0 ? (
                    <div className="rounded-lg border border-amber-200 bg-amber-50/40 p-4 dark:border-amber-900 dark:bg-amber-950/20">
                      <p className="text-sm font-medium text-foreground">Approved changes that still need manual work</p>
                      <p className="mt-1 text-xs text-muted-foreground">
                        {manualOnlyActions.length} action{manualOnlyActions.length !== 1 ? "s" : ""} are outside one-click publishing because they still need manual work or are not supported yet.
                      </p>
                      {manualOnlyActions.some((action) => action.type === "UPDATE_META_DESCRIPTION" && action.cms_resource_type === "product") && (
                        <p className="mt-2 text-xs text-amber-800 dark:text-amber-300">
                          Product meta description updates stay manual for now because SmartGEO blocks one-click publishing on WooCommerce products.
                        </p>
                      )}
                    </div>
                  ) : null}
                </div>
              )}
            </CardContent>
          </Card>
        </div>

        <div className="space-y-6">
          {/* â”€â”€ Deployment readiness status â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€ */}
          <Card>
              <CardHeader className="pb-3">
              <CardTitle className="text-base">Publishing status</CardTitle>
              </CardHeader>
            <CardContent>
              <div className="flex items-center gap-3">
                {isCmsConnected ? (
                  selectedIds.size > 0 ? (
                  <>
                    <div className="flex h-8 w-8 items-center justify-center rounded-full bg-green-100 dark:bg-green-900/30">
                      <CheckCircle2 className="h-4 w-4 text-green-600" />
                    </div>
                    <div>
                      <p className="text-sm font-medium text-foreground">Ready</p>
                      <p className="text-xs text-muted-foreground">
                        <span className="font-data tabular-nums">{selectedIds.size}</span>
                        {" "}change{selectedIds.size !== 1 ? "s" : ""} across{" "}
                        <span className="font-data tabular-nums">{uniquePages}</span>
                        {" "}page{uniquePages !== 1 ? "s" : ""} ready to publish.
                      </p>
                    </div>
                  </>
                  ) : (
                  <>
                    <div className="flex h-8 w-8 items-center justify-center rounded-full bg-muted">
                      <CircleDot className="h-4 w-4 text-muted-foreground" />
                    </div>
                    <div>
                      <p className="text-sm font-medium text-foreground">No changes ready</p>
                      <p className="text-xs text-muted-foreground">Approve publishable changes first, then come back here.</p>
                    </div>
                  </>
                  )
                ) : (
                  <>
                    <div className="flex h-8 w-8 items-center justify-center rounded-full bg-amber-100 dark:bg-amber-900/30">
                      <AlertCircle className="h-4 w-4 text-amber-600" />
                    </div>
                    <div>
                      <p className="text-sm font-medium text-foreground">CMS connection required</p>
                      <p className="text-xs text-muted-foreground">Connect your CMS before any selected changes can be published.</p>
                    </div>
                  </>
                )}
              </div>
            </CardContent>
          </Card>

          {/* â”€â”€ Type breakdown summary â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€ */}
          {actionsByType.length > 0 && (
            <Card>
              <CardHeader className="pb-3">
                <CardTitle className="text-base">Change breakdown</CardTitle>
                <CardDescription>
                  Changes grouped by type
                </CardDescription>
              </CardHeader>
              <CardContent>
                <div className="space-y-2">
                  {actionsByType.map(([type, count]) => (
                    <div key={type} className="flex items-center justify-between rounded-md border border-border px-3 py-2">
                      <span className="text-sm text-foreground">{type}</span>
                      <Badge variant="secondary" className="font-data tabular-nums">
                        {count}
                      </Badge>
                    </div>
                  ))}
                </div>
              </CardContent>
            </Card>
          )}
        </div>
      </div>

      {/* â”€â”€ Execution Timeline â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€ */}
      <div className="mt-8">
        <ExecutionTimeline projectId={projectId} refreshTrigger={timelineRefresh} />
      </div>

      <ExecuteActionsDialog 
        projectId={projectId}
        actionIds={reviewActionIds}
        open={executeDialogOpen}
        onOpenChange={(open) => {
          setExecuteDialogOpen(open)
          if (!open) setReviewActionIds([])
        }}
        onExecute={handleExecute}
        onSchedule={handleSchedule}
      />
    </div>
  )
}
