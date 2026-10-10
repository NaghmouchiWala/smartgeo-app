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
import { applyActions, getProjectExecutions, scheduleActions } from "@/lib/executions-api"
import type { DashboardAction, PrioritizedActionsResponse } from "@/lib/action-types"
import { ApplyV0ReadinessCard } from "./apply-v0-readiness-card"
import { ExecuteActionsDialog } from "./execute-actions-dialog"
import { ExecutionTimeline } from "./execution-timeline"
import { CompanionBadge, RecommendationConfidenceBadge, VisibleContentBadge, WritePolicyBadge } from "./write-policy-badge"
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

const PAGE_SIZE = 50

const PLATFORM_META: Record<string, { label: string; icon: typeof ShoppingBag; color: string }> = {
  wordpress: { label: "WordPress", icon: Globe, color: "bg-[rgb(var(--c-fg)/0.06)] border border-hair" },
  shopify: { label: "Shopify", icon: ShoppingBag, color: "bg-[rgb(var(--c-fg)/0.06)] border border-hair" },
  woocommerce: { label: "WooCommerce", icon: Store, color: "bg-[rgb(var(--c-fg)/0.06)] border border-hair" },
  prestashop: { label: "PrestaShop", icon: Package, color: "bg-[rgb(var(--c-fg)/0.06)] border border-hair" },
  magento: { label: "Magento", icon: Layers, color: "bg-[rgb(var(--c-fg)/0.06)] border border-hair" },
}

const MANUAL_PLATFORMS = [
  { id: "shopify", label: "Shopify", icon: ShoppingBag, color: "bg-[rgb(var(--c-fg)/0.06)] border border-hair" },
  { id: "woocommerce", label: "WooCommerce", icon: Store, color: "bg-[rgb(var(--c-fg)/0.06)] border border-hair" },
  { id: "prestashop", label: "PrestaShop", icon: Package, color: "bg-[rgb(var(--c-fg)/0.06)] border border-hair" },
  { id: "magento", label: "Magento", icon: Layers, color: "bg-[rgb(var(--c-fg)/0.06)] border border-hair" },
]

const POTENTIALLY_DEPLOYABLE_ACTION_TYPES = new Set([
  "ADD_FAQ_SCHEMA",
  "UPDATE_TITLE",
  "ADD_H1",
  "UPDATE_META_DESCRIPTION",
  "ADD_ALT_TEXT",
])

function isReauditBlocked(action: DashboardAction) {
  return Boolean(action.needs_reaudit || action.stale_engine)
}

function getQualitySafetyBlocker(action: DashboardAction) {
  const gate = action.quality_gate
  if (gate?.visible === false) return "Hidden by recommendation safety checks"
  if (gate?.snapshot_reliable === false || action.snapshot_reliable === false) return "Page evidence is not reliable enough"
  if (gate?.payload_safe === false || action.payload_safe === false) return "Generated change is not safe enough"
  if (gate?.publish_eligible === false || action.publish_eligible === false) return "Review-only change"
  return null
}

export function DashboardDeployTab({
  projectId,
  refreshTrigger = 0,
  onOpenRecommendations,
}: {
  projectId: string
  refreshTrigger?: number
  onOpenRecommendations?: () => void
}) {
  const [approvedActions, setApprovedActions] = useState<DashboardAction[]>([])
  const [currentPage, setCurrentPage] = useState(1)
  const [loading, setLoading] = useState(true)
  const [error, setError] = useState<string | null>(null)
  const [selectedPlatform, setSelectedPlatform] = useState<string | null>(null)
  const [cmsStatus, setCmsStatus] = useState<CmsStatusResponse | null>(null)
  const [cmsLoading, setCmsLoading] = useState(true)
  
  const [executeDialogOpen, setExecuteDialogOpen] = useState(false)
  const [reviewActionIds, setReviewActionIds] = useState<string[]>([])
  const [timelineRefresh, setTimelineRefresh] = useState(0)
  const [scheduledActionIds, setScheduledActionIds] = useState<Set<string>>(new Set())
  const [runningActionIds, setRunningActionIds] = useState<Set<string>>(new Set())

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
        // CMS status fetch failed; fall back to manual selection.
      } finally {
        setCmsLoading(false)
      }
    }
    void loadCmsStatus()
  }, [projectId, refreshTrigger])

  const loadExecutionActionIds = useCallback(
    async (status: "SCHEDULED" | "APPLYING") => {
      const actionIds = new Set<string>()
      let offset = 0
      let total = 0

      do {
        const res = await getProjectExecutions(projectId, { status, limit: 100, offset })
        for (const item of res.items) {
          if (item.action_id) {
            actionIds.add(item.action_id)
          }
        }
        total = res.total ?? (offset + res.items.length)
        offset += res.items.length
        if (res.items.length === 0) break
      } while (offset < total)

      return actionIds
    },
    [projectId],
  )

  const loadApproved = useCallback(async () => {
    try {
      setLoading(true)
      setError(null)
      const allApproved: DashboardAction[] = []
      let offset = 0
      let total = 0
      do {
        const res = await fetchJSON<PrioritizedActionsResponse>(`/projects/${projectId}/actions/prioritized`, {
          status: "APPROVED",
          limit: 100,
          offset,
          scan_scope: "latest_completed",
        })
        if (res.error) throw new Error(res.error)
        const items = res.data?.items || []
        total = res.data?.total ?? items.length
        allApproved.push(...items)
        offset += items.length
        if (items.length === 0) break
      } while (offset < total)

      const [scheduledIds, applyingIds] = await Promise.all([
        loadExecutionActionIds("SCHEDULED"),
        loadExecutionActionIds("APPLYING"),
      ])

      setApprovedActions(allApproved)
      setScheduledActionIds(scheduledIds)
      setRunningActionIds(applyingIds)
    } catch (err) {
      setError(err instanceof Error ? err.message : "Failed to load actions")
    } finally {
      setLoading(false)
    }
  }, [loadExecutionActionIds, projectId])

  useEffect(() => {
    void loadApproved()
  }, [loadApproved, refreshTrigger])

  useEffect(() => {
    setCurrentPage(1)
  }, [projectId, refreshTrigger])

  const isCmsConnected = cmsStatus?.status === "CONNECTED"
  const faqCompanionReady = Boolean(
    isCmsConnected
      && cmsStatus?.cms_type === "wordpress"
      && cmsStatus?.companion_installed
      && cmsStatus?.companion_compatible
      && (cmsStatus?.companion_capabilities || []).includes("companion_faq_render")
      && (cmsStatus?.companion_capabilities || []).includes("companion_jsonld_render"),
  )

  const hasDeployableFaqPayload = useCallback((action: DashboardAction) => {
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
    (action: DashboardAction) => {
      if (isReauditBlocked(action)) {
        return false
      }
      if (getQualitySafetyBlocker(action)) {
        return false
      }
      const policy = action.write_policy
      if (policy) {
        return policy.safe === true && policy.mode !== "manual_review"
      }
      if (!POTENTIALLY_DEPLOYABLE_ACTION_TYPES.has(action.type)) {
        return false
      }
      const isProductPage = action.page_type === "product" || (!action.page_type && action.cms_resource_type === "product")
      if (action.type === "UPDATE_META_DESCRIPTION" && isProductPage) {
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
  const scheduledActions = useMemo(
    () => deployableActions.filter((action) => scheduledActionIds.has(action.id)),
    [deployableActions, scheduledActionIds],
  )
  const runningActions = useMemo(
    () => deployableActions.filter((action) => runningActionIds.has(action.id)),
    [deployableActions, runningActionIds],
  )
  const readyActions = useMemo(
    () => deployableActions.filter((action) => !scheduledActionIds.has(action.id) && !runningActionIds.has(action.id)),
    [deployableActions, runningActionIds, scheduledActionIds],
  )
  const blockedReauditActions = useMemo(
    () =>
      approvedActions.filter(
        (action) => isReauditBlocked(action) && !scheduledActionIds.has(action.id) && !runningActionIds.has(action.id),
      ),
    [approvedActions, runningActionIds, scheduledActionIds],
  )
  const blockedSafetyActions = useMemo(
    () =>
      approvedActions.filter(
        (action) =>
          Boolean(getQualitySafetyBlocker(action))
          && !isReauditBlocked(action)
          && !scheduledActionIds.has(action.id)
          && !runningActionIds.has(action.id),
      ),
    [approvedActions, runningActionIds, scheduledActionIds],
  )
  const manualOnlyActions = useMemo(
    () =>
      approvedActions.filter(
        (action) =>
          !isActionDeployable(action)
          && !isReauditBlocked(action)
          && !getQualitySafetyBlocker(action)
          && !scheduledActionIds.has(action.id)
          && !runningActionIds.has(action.id),
      ),
    [approvedActions, isActionDeployable, runningActionIds, scheduledActionIds],
  )
  const companionRecommended = useMemo(
    () => manualOnlyActions.some((action) => action.write_policy?.companion_recommended),
    [manualOnlyActions],
  )
  const totalPages = Math.ceil(Math.max(readyActions.length, 0) / PAGE_SIZE)
  const safePage = Math.min(Math.max(currentPage, 1), Math.max(totalPages, 1))
  const paginatedReadyActions = useMemo(
    () => readyActions.slice((safePage - 1) * PAGE_SIZE, safePage * PAGE_SIZE),
    [readyActions, safePage],
  )

  useEffect(() => {
    if (currentPage !== safePage) {
      setCurrentPage(safePage)
    }
  }, [currentPage, safePage])

  // Per-action selection.
  const {
    selectedIds,
    selectedIdArray: selectedActionIds,
    toggleAction,
    toggleAll: toggleAllActions,
    allSelected,
  } = useActionSelection(paginatedReadyActions)

  const platformLabel = useMemo(() => {
    if (isCmsConnected && cmsStatus?.cms_type) {
      return PLATFORM_META[cmsStatus.cms_type]?.label ?? cmsStatus.cms_type
    }
    if (selectedPlatform) {
      return PLATFORM_META[selectedPlatform]?.label ?? selectedPlatform
    }
    return ""
  }, [isCmsConnected, cmsStatus, selectedPlatform])


  // Summaries are derived from selected actions, not all deployable actions.
  const selectedActions = useMemo(
    () => paginatedReadyActions.filter(a => selectedIds.has(a.id)),
    [paginatedReadyActions, selectedIds],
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

  const handlePublishAgain = useCallback(() => {
    void loadApproved()
    document.getElementById("controlled-publish-card")?.scrollIntoView({ behavior: "smooth", block: "start" })
  }, [loadApproved])

  if (error) {
    return (
      <div className="p-6">
        <div className="rounded-[var(--r-3)] border border-[var(--bad-line)] bg-[var(--bad-bg)] p-8">
          <p className="font-medium text-bad">Error: {error}</p>
        </div>
      </div>
    )
  }

  return (
    <div className="min-w-0 space-y-5 p-4 sm:space-y-6 sm:p-6">
      <div className="grid min-w-0 grid-cols-1 gap-5 lg:grid-cols-3 lg:gap-6">
        <div className="min-w-0 space-y-5 sm:space-y-6 lg:col-span-2">
          {/* Platform / CMS connection card */}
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
            <Card className="dash-card border-[var(--ok-line)]">
              <CardHeader className="pb-3">
                <CardTitle className="flex items-center gap-2 text-base">
                  <Plug className="h-4 w-4 text-ok" />
                  CMS connected
                </CardTitle>
              </CardHeader>
              <CardContent>
                <div className="flex flex-col gap-4 sm:flex-row sm:items-center">
                  {(() => {
                    const meta = PLATFORM_META[cmsStatus?.cms_type ?? ""] ?? PLATFORM_META.wordpress
                    const Icon = meta.icon
                    return (
                      <div className={`flex h-12 w-12 items-center justify-center rounded-[var(--r-2)] text-ink-1 ${meta.color}`}>
                        <Icon className="h-6 w-6" />
                      </div>
                    )
                  })()}
                  <div className="min-w-0">
                    <p className="font-medium text-foreground">{platformLabel}</p>
                    {cmsStatus?.base_url && (
                      <p className="break-all text-xs text-muted-foreground sm:truncate">{cmsStatus.base_url.replace(/^https?:\/\//, "")}</p>
                    )}
                    {cmsStatus?.last_sync_at && (
                      <p className="mt-0.5 text-xs text-muted-foreground">
                        Last synced {new Date(cmsStatus.last_sync_at).toLocaleDateString()}
                      </p>
                    )}
                    {cmsStatus?.updated_at && (
                      <p className="mt-0.5 text-xs text-muted-foreground">
                        Connection updated {new Date(cmsStatus.updated_at).toLocaleDateString()}
                      </p>
                    )}
                  </div>
                  <Badge variant="outline" className="tone-ok sm:ml-auto">
                    Connected
                  </Badge>
                </div>
              </CardContent>
            </Card>
          ) : (
            <Card className="dash-card border-[var(--warn-line)]">
              <CardHeader className="pb-3">
                <CardTitle className="flex items-center gap-2 text-base">
                  <AlertCircle className="h-4 w-4 text-warn" />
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
                        className={`flex flex-col items-center gap-2.5 rounded-[var(--r-3)] border-2 p-4 transition-all duration-[240ms] ease-[var(--e-out-quart)] ${
                          isSelected
                            ? "border-chrome bg-[rgb(var(--c-chrome)/0.08)] text-ink-1"
                            : "border-hair text-ink-2 hover:border-hair-3 hover:bg-[rgb(var(--c-fg)/0.04)]"
                        }`}
                      >
                        <div
                          className={`flex h-10 w-10 items-center justify-center rounded-[var(--r-2)] text-sm font-bold text-ink-1 ${platform.color}`}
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

          {/* Approved actions list */}
          <Card>
            <CardHeader className="flex flex-col gap-3 pb-3 sm:flex-row sm:items-center sm:justify-between">
              <div>
                <CardTitle className="text-base">Approved changes</CardTitle>
                <CardDescription>
                  {loading
                    ? "Loading..."
                    : selectedIds.size === paginatedReadyActions.length
                      ? `${readyActions.length} approved change${readyActions.length !== 1 ? "s" : ""} to check`
                      : `${selectedIds.size} of ${readyActions.length} selected for preview`}
                </CardDescription>
              </div>
              <Button 
                size="sm" 
                className="w-full gap-2 sm:w-auto"
                disabled={!canDeploy} 
                onClick={openExecuteReview}
              >
                <Rocket className="h-4 w-4" />
                Check & preview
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
                  title="No approved changes yet"
                  description="Approve safe changes first, then review them here before publishing."
                />
              ) : (
                <div className="space-y-4">
                  {approvedActions.some((action) => action.type === "ADD_FAQ_SCHEMA") && !faqCompanionReady && (
                    <div className="tone-warn rounded-[var(--r-2)] border p-3 text-sm">
                      FAQ actions are approved, but they still need manual publishing until a compatible SmartGEO Companion is installed.
                    </div>
                  )}
                  {/* Meta description plugin notice */}
                  {isCmsConnected && manualOnlyActions.some((a) => a.type === "UPDATE_META_DESCRIPTION" && a.cms_resource_type === "product") && (
                    <div className="tone-info flex gap-2.5 rounded-[var(--r-2)] border p-3 text-xs">
                      <Info className="mt-0.5 h-4 w-4 shrink-0 text-[var(--info)]" />
                      <div>
                        <p className="font-medium">Meta description publishing depends on page type</p>
                        <p className="mt-0.5 text-ink-2">
                          Some WooCommerce product descriptions need a confirmed SEO field before SmartGEO can publish them safely.
                          SmartGEO Companion can unlock that safer path on supported WordPress SEO setups.
                        </p>
                      </div>
                    </div>
                  )}
                  {readyActions.length > 0 ? (
                    <div className="space-y-2">
                      <div className="flex items-center gap-2 pb-1 border-b border-border mb-2">
                        <Checkbox
                          id="select-all-actions"
                          checked={allSelected}
                          onCheckedChange={toggleAllActions}
                        />
                        <label htmlFor="select-all-actions" className="text-xs font-medium text-muted-foreground cursor-pointer">
                          {selectedIds.size === paginatedReadyActions.length ? "Deselect all" : "Select all"}
                        </label>
                        {selectedIds.size > 0 && selectedIds.size < paginatedReadyActions.length && (
                          <span className="text-xs text-muted-foreground">({selectedIds.size} selected)</span>
                        )}
                      </div>
                      {paginatedReadyActions.map((action) => (
                    (() => {
                      const rawClicks = action.gsc_metrics?.clicks
                      const safeClicks = typeof rawClicks === "number" && Number.isFinite(rawClicks) ? rawClicks : null

                      return (
                        <div key={action.id} className={`flex items-center gap-4 rounded-[var(--r-2)] border p-3 transition-colors duration-[240ms] ease-[var(--e-out-quart)] ${
                          selectedIds.has(action.id)
                            ? "border-[rgb(var(--c-chrome)/0.28)] bg-[rgb(var(--c-chrome)/0.06)]"
                            : "border-hair bg-[var(--s-sunken)] opacity-75"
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
                              <WritePolicyBadge mode={action.write_policy?.mode} />
                              {action.write_policy?.mode === "companion_enhanced" ? <CompanionBadge /> : null}
                              {action.write_policy?.applies_to_visible_content ? <VisibleContentBadge /> : null}
                              <RecommendationConfidenceBadge confidence={action.recommendation_confidence} />
                              {action.needs_reaudit ? (
                                <Badge variant="secondary" className="text-xs tone-warn">
                                  Re-audit
                                </Badge>
                              ) : null}
                              {(action.type === "UPDATE_META_DESCRIPTION"
                                && (action.page_type === "product" || (!action.page_type && action.cms_resource_type === "product"))) && (
                                <Badge variant="secondary" className="gap-1 text-xs tone-info">
                                  <Info className="h-3 w-3" />
                                  Product SEO field
                                </Badge>
                              )}
                            </div>
                            <p className="truncate font-data text-xs text-muted-foreground">
                              {action.url.replace(/^https?:\/\//, "")}
                            </p>
                            {(action.problem_summary || action.value_summary) && (
                              <p className="mt-1 line-clamp-2 text-xs text-muted-foreground">
                                {action.problem_summary || action.value_summary}
                              </p>
                            )}
                          </div>
                          <div className="hidden shrink-0 text-right text-xs text-muted-foreground sm:block">
                            {safeClicks !== null && <p><span className="font-data tabular-nums">{safeClicks.toLocaleString()}</span> clicks</p>}
                          </div>
                        </div>
                      )
                    })()
                      ))}
                      {totalPages > 1 ? (
                        <div className="flex items-center justify-between border-t border-border pt-3 mt-3 text-xs text-muted-foreground">
                          <p>
                            Showing <span className="font-data tabular-nums">{Math.min(readyActions.length, (safePage - 1) * PAGE_SIZE + 1)}</span>-
                            <span className="font-data tabular-nums">{Math.min(safePage * PAGE_SIZE, readyActions.length)}</span> of{" "}
                            <span className="font-data tabular-nums">{readyActions.length}</span>
                          </p>
                          <div className="flex gap-2">
                            <Button
                              variant="outline"
                              size="sm"
                              onClick={() => setCurrentPage((page) => Math.max(1, page - 1))}
                              disabled={safePage <= 1}
                            >
                              Previous
                            </Button>
                            <Button
                              variant="outline"
                              size="sm"
                              onClick={() => setCurrentPage((page) => Math.min(totalPages, page + 1))}
                              disabled={safePage >= totalPages}
                            >
                              Next
                            </Button>
                          </div>
                        </div>
                      ) : null}
                    </div>
                  ) : (
                    <div className="rounded-lg border border-dashed border-border p-4 text-sm text-muted-foreground">
                      No approved changes are ready for safe publishing yet.
                    </div>
                  )}

                  {(scheduledActions.length > 0 || runningActions.length > 0) ? (
                    <div className="rounded-[var(--r-3)] border border-[var(--info-line)] bg-[var(--info-bg)] p-4">
                      <p className="text-sm font-medium text-foreground">Already in progress</p>
                      <p className="mt-1 text-xs text-muted-foreground">
                        {scheduledActions.length} scheduled and {runningActions.length} running action{scheduledActions.length + runningActions.length !== 1 ? "s" : ""} are excluded until their executions finish.
                      </p>
                    </div>
                  ) : null}

                  {blockedReauditActions.length > 0 ? (
                    <div className="rounded-[var(--r-3)] border border-[var(--warn-line)] bg-[var(--warn-bg)] p-4">
                      <p className="text-sm font-medium text-foreground">Blocked by re-audit</p>
                      <p className="mt-1 text-xs text-muted-foreground">
                        {blockedReauditActions.length} approved action{blockedReauditActions.length !== 1 ? "s need" : " needs"} a fresh scan before publishing because a newer audit changed the page context.
                      </p>
                    </div>
                  ) : null}

                  {blockedSafetyActions.length > 0 ? (
                    <div className="rounded-[var(--r-3)] border border-[var(--bad-line)] bg-[var(--bad-bg)] p-4">
                      <p className="text-sm font-medium text-foreground">Blocked by safety checks</p>
                      <p className="mt-1 text-xs text-muted-foreground">
                        {blockedSafetyActions.length} approved action{blockedSafetyActions.length !== 1 ? "s need" : " needs"} stronger page evidence or a safer change before publishing.
                      </p>
                    </div>
                  ) : null}

                  {manualOnlyActions.length > 0 ? (
                    <div className="rounded-[var(--r-3)] border border-[var(--warn-line)] bg-[var(--warn-bg)] p-4">
                      <p className="text-sm font-medium text-foreground">Approved changes that still need manual work</p>
                      <p className="mt-1 text-xs text-muted-foreground">
                        {manualOnlyActions.length} action{manualOnlyActions.length !== 1 ? "s" : ""} still need manual review or a supported CMS path before publishing.
                      </p>
                      {companionRecommended && (
                        <p className="mt-2 text-xs text-warn">
                          This site has SEO paths that are safer with SmartGEO Companion. Installing it enables more precise SEO-only publishing on supported WordPress setups.
                        </p>
                      )}
                      {manualOnlyActions.some(
                        (action) =>
                          action.type === "UPDATE_META_DESCRIPTION"
                          && (action.page_type === "product" || (!action.page_type && action.cms_resource_type === "product")),
                      ) && (
                        <p className="mt-2 text-xs text-warn">
                          Product meta description updates stay manual until SmartGEO confirms the exact SEO field to update.
                        </p>
                      )}
                    </div>
                  ) : null}
                </div>
              )}
            </CardContent>
          </Card>
        </div>

        <div className="min-w-0 space-y-5 sm:space-y-6">
          <div id="controlled-publish-card">
            <ApplyV0ReadinessCard
              projectId={projectId}
              refreshTrigger={refreshTrigger + timelineRefresh}
              onOpenRecommendations={onOpenRecommendations}
            />
          </div>
          {/* Deployment readiness status */}
          <Card>
              <CardHeader className="pb-3">
              <CardTitle className="text-base">Publishing readiness</CardTitle>
              </CardHeader>
            <CardContent>
              <div className="flex items-center gap-3">
                {isCmsConnected ? (
                  selectedIds.size > 0 ? (
                  <>
                    <div className="flex h-8 w-8 items-center justify-center rounded-full border border-[var(--ok-line)] bg-[var(--ok-bg)]">
                      <CheckCircle2 className="h-4 w-4 text-ok" />
                    </div>
                    <div>
                      <p className="text-sm font-medium text-foreground">Preview needed</p>
                      <p className="text-xs text-muted-foreground">
                        <span className="font-data tabular-nums">{selectedIds.size}</span>
                        {" "}change{selectedIds.size !== 1 ? "s" : ""} across{" "}
                        <span className="font-data tabular-nums">{uniquePages}</span>
                        {" "}page{uniquePages !== 1 ? "s" : ""} selected. Run the preview before publishing.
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
                      <p className="text-xs text-muted-foreground">Approve safe changes first, then come back here.</p>
                    </div>
                  </>
                  )
                ) : (
                  <>
                    <div className="flex h-8 w-8 items-center justify-center rounded-full border border-[var(--warn-line)] bg-[var(--warn-bg)]">
                      <AlertCircle className="h-4 w-4 text-warn" />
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

          {/* Type breakdown summary */}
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
                    <div key={type} className="flex items-center justify-between rounded-[var(--r-2)] border border-hair bg-fg-faint px-3 py-2">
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

      {/* Execution Timeline */}
      <div className="mt-8">
      <ExecutionTimeline
        projectId={projectId}
        refreshTrigger={timelineRefresh}
        onExecutionChanged={loadApproved}
        onPublishAgain={handlePublishAgain}
      />
      </div>

      <ExecuteActionsDialog 
        projectId={projectId}
        actionIds={reviewActionIds}
        cmsStatus={cmsStatus}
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
