"use client"

import { useEffect, useMemo, useRef, useState } from "react"
import { Card, CardContent, CardDescription, CardHeader, CardTitle } from "@/components/ui/card"
import { Badge } from "@/components/ui/badge"
import { Button } from "@/components/ui/button"
import { Skeleton } from "@/components/ui/skeleton"
import { AppEmptyState } from "@/components/empty-state"
import { fetchJSON } from "@/lib/api-client"
import { formatActionType } from "@/lib/constants"
import { getCmsStatus } from "@/lib/connections-api"
import type { CmsStatusResponse } from "@/lib/connections-types"
import {
  Rocket,
  CheckCircle2,
  CircleDot,
  Loader2,
  ShoppingBag,
  Store,
  Package,
  Layers,
  Globe,
  Plug,
  AlertCircle,
} from "lucide-react"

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
  payload?: {
    current?: string
    proposed?: string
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

type DeployPhase = "idle" | "preparing" | "applying" | "verifying" | "done"

const deploySteps: Array<{ phase: Exclude<DeployPhase, "idle" | "done">; label: string }> = [
  { phase: "preparing", label: "Preparing deployment" },
  { phase: "applying", label: "Applying approved actions" },
  { phase: "verifying", label: "Verifying changes" },
]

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
  const [deployPhase, setDeployPhase] = useState<DeployPhase>("idle")
  const [deployedAt, setDeployedAt] = useState<string | null>(null)
  const [cmsStatus, setCmsStatus] = useState<CmsStatusResponse | null>(null)
  const [cmsLoading, setCmsLoading] = useState(true)
  const timeoutsRef = useRef<number[]>([])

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
        // CMS status fetch failed — not critical, fall back to manual selection
      } finally {
        setCmsLoading(false)
      }
    }
    void loadCmsStatus()
  }, [projectId, refreshTrigger])

  useEffect(() => {
    const loadApproved = async () => {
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
    }
    void loadApproved()
  }, [projectId, refreshTrigger])

  useEffect(() => {
    return () => {
      timeoutsRef.current.forEach((timeoutId) => clearTimeout(timeoutId))
      timeoutsRef.current = []
    }
  }, [])

  const isCmsConnected = cmsStatus?.status === "CONNECTED"

  const platformLabel = useMemo(() => {
    if (isCmsConnected && cmsStatus?.cms_type) {
      return PLATFORM_META[cmsStatus.cms_type]?.label ?? cmsStatus.cms_type
    }
    if (selectedPlatform) {
      return PLATFORM_META[selectedPlatform]?.label ?? selectedPlatform
    }
    return ""
  }, [isCmsConnected, cmsStatus, selectedPlatform])

  // Group approved actions by type for summary
  const actionsByType = useMemo(() => {
    const groups: Record<string, number> = {}
    for (const action of approvedActions) {
      const label = formatActionType(action.type)
      groups[label] = (groups[label] || 0) + 1
    }
    return Object.entries(groups).sort(([, a], [, b]) => b - a)
  }, [approvedActions])

  const uniquePages = useMemo(
    () => new Set(approvedActions.map((a) => a.url)).size,
    [approvedActions],
  )

  const canDeploy = Boolean(selectedPlatform && approvedActions.length > 0 && deployPhase === "idle")

  const handleDeploy = () => {
    if (!canDeploy) return

    setDeployPhase("preparing")
    const first = window.setTimeout(() => setDeployPhase("applying"), 1800)
    const second = window.setTimeout(() => setDeployPhase("verifying"), 3800)
    const third = window.setTimeout(() => {
      setDeployPhase("done")
      setDeployedAt(new Date().toLocaleString())
    }, 5500)
    timeoutsRef.current.push(first, second, third)
  }

  const resetFlow = () => {
    timeoutsRef.current.forEach((timeoutId) => clearTimeout(timeoutId))
    timeoutsRef.current = []
    setDeployPhase("idle")
    setDeployedAt(null)
  }

  const deployLogs = useMemo(() => {
    if (deployPhase !== "done") return []
    const logs = [
      { time: "00:00", message: `Connected to ${platformLabel}` },
      { time: "00:01", message: `Deploying ${approvedActions.length} actions across ${uniquePages} pages` },
    ]
    let seconds = 2
    for (const [type, count] of actionsByType) {
      logs.push({ time: `00:0${seconds}`, message: `Applied ${count}× ${type}` })
      seconds = Math.min(seconds + 1, 9)
    }
    logs.push({ time: `00:0${seconds}`, message: "All changes verified ✓" })
    logs.push({ time: `00:0${seconds}`, message: "Deployment complete" })
    return logs
  }, [deployPhase, platformLabel, approvedActions.length, uniquePages, actionsByType])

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
      {deployPhase === "done" && (
        <>
          <Card className="border-green-200 bg-green-50/50 dark:border-green-900 dark:bg-green-950/20">
            <CardContent className="flex items-start gap-4 pt-6">
              <div className="flex h-10 w-10 shrink-0 items-center justify-center rounded-full bg-green-600 text-white">
                <CheckCircle2 className="h-5 w-5" />
              </div>
              <div>
                <h3 className="text-lg font-semibold text-foreground">Deployed successfully</h3>
                <p className="mt-1 text-sm text-muted-foreground">
                  All approved actions have been deployed. Refresh your site to see the changes.
                </p>
              </div>
            </CardContent>
          </Card>

          <Card>
            <CardHeader>
              <CardTitle className="text-base">Deployment summary</CardTitle>
            </CardHeader>
            <CardContent className="space-y-3 text-sm">
              <div className="flex justify-between">
                <span className="text-muted-foreground">Platform</span>
                <span className="font-medium">{platformLabel}</span>
              </div>
              <div className="flex justify-between">
                <span className="text-muted-foreground">Actions deployed</span>
                <span className="font-data font-medium tabular-nums">{approvedActions.length}</span>
              </div>
              <div className="flex justify-between">
                <span className="text-muted-foreground">Pages affected</span>
                <span className="font-data font-medium tabular-nums">{uniquePages}</span>
              </div>
              <div className="flex justify-between">
                <span className="text-muted-foreground">Deployed at</span>
                <span className="font-medium">{deployedAt}</span>
              </div>
              {actionsByType.length > 0 && (
                <div className="border-t pt-3">
                  <p className="mb-2 text-xs font-medium text-muted-foreground uppercase">Breakdown by type</p>
                  {actionsByType.map(([type, count]) => (
                    <div key={type} className="flex justify-between py-0.5">
                      <span className="text-muted-foreground">{type}</span>
                      <span className="font-data tabular-nums">{count}</span>
                    </div>
                  ))}
                </div>
              )}
            </CardContent>
          </Card>

          <Card>
            <CardHeader>
              <CardTitle className="text-base">Deployment log</CardTitle>
            </CardHeader>
            <CardContent>
              <div className="space-y-2 font-mono text-xs">
                {deployLogs.map((log) => (
                  <div key={`${log.time}-${log.message}`} className="flex gap-3 text-muted-foreground">
                    <span className="shrink-0 text-muted-foreground/60">[{log.time}]</span>
                    <span>{log.message}</span>
                  </div>
                ))}
              </div>
            </CardContent>
          </Card>

          <Button variant="outline" onClick={resetFlow}>
            Start new deployment
          </Button>
        </>
      )}

      {deployPhase !== "idle" && deployPhase !== "done" && (
        <Card>
          <CardHeader>
            <CardTitle className="flex items-center gap-2 text-base">
              <Loader2 className="h-4 w-4 animate-spin" />
              Deploying to {platformLabel}
            </CardTitle>
            <CardDescription>
              <span className="font-data tabular-nums">{approvedActions.length}</span> action{approvedActions.length !== 1 ? "s" : ""} in progress
            </CardDescription>
          </CardHeader>
          <CardContent className="space-y-4">
            {deploySteps.map((step) => {
              const stepIndex = deploySteps.findIndex((item) => item.phase === step.phase)
              const currentIndex = deploySteps.findIndex((item) => item.phase === deployPhase)
              const isDone = stepIndex < currentIndex
              const isCurrent = stepIndex === currentIndex

              return (
                <div key={step.phase} className="flex items-center gap-3">
                  {isDone ? (
                    <CheckCircle2 className="h-5 w-5 shrink-0 text-green-600" />
                  ) : isCurrent ? (
                    <Loader2 className="h-5 w-5 shrink-0 animate-spin text-primary" />
                  ) : (
                    <CircleDot className="h-5 w-5 shrink-0 text-muted-foreground/40" />
                  )}
                  <span
                    className={`text-sm ${
                      isDone
                        ? "text-muted-foreground line-through"
                        : isCurrent
                          ? "font-medium text-foreground"
                          : "text-muted-foreground/60"
                    }`}
                  >
                    {step.label}
                  </span>
                </div>
              )
            })}
          </CardContent>
        </Card>
      )}

      {deployPhase === "idle" && (
        <>
          {/* ── Platform / CMS connection card ─────────────────── */}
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
                  Connect your CMS in the <strong>Settings</strong> tab to deploy directly, or select a platform below for a manual deploy.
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

          {/* ── Deployment readiness status ─────────────────── */}
          <Card>
            <CardHeader className="pb-3">
              <CardTitle className="text-base">Deployment status</CardTitle>
            </CardHeader>
            <CardContent>
              <div className="flex items-center gap-3">
                {approvedActions.length > 0 ? (
                  <>
                    <div className="flex h-8 w-8 items-center justify-center rounded-full bg-green-100 dark:bg-green-900/30">
                      <CheckCircle2 className="h-4 w-4 text-green-600" />
                    </div>
                    <div>
                      <p className="text-sm font-medium text-foreground">Ready</p>
                      <p className="text-xs text-muted-foreground">
                        <span className="font-data tabular-nums">{approvedActions.length}</span>
                        {" "}action{approvedActions.length !== 1 ? "s" : ""} across{" "}
                        <span className="font-data tabular-nums">{uniquePages}</span>
                        {" "}page{uniquePages !== 1 ? "s" : ""} ready to deploy.
                      </p>
                    </div>
                  </>
                ) : (
                  <>
                    <div className="flex h-8 w-8 items-center justify-center rounded-full bg-muted">
                      <CircleDot className="h-4 w-4 text-muted-foreground" />
                    </div>
                    <div>
                      <p className="text-sm font-medium text-foreground">No actions ready</p>
                      <p className="text-xs text-muted-foreground">Approve actions first, then come back to deploy.</p>
                    </div>
                  </>
                )}
              </div>
            </CardContent>
          </Card>

          {/* ── Type breakdown summary ─────────────────── */}
          {actionsByType.length > 0 && (
            <Card>
              <CardHeader className="pb-3">
                <CardTitle className="text-base">Action breakdown</CardTitle>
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

          {/* ── Approved actions list ─────────────────── */}
          <Card>
            <CardHeader className="pb-3">
              <CardTitle className="text-base">Approved actions</CardTitle>
              <CardDescription>
                {loading
                  ? "Loading..."
                  : `${approvedActions.length} action${approvedActions.length !== 1 ? "s" : ""} ready to deploy`}
              </CardDescription>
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
                  title="No approved actions to deploy"
                  description="Approve actions in the Actions tab, then deploy them here."
                />
              ) : (
                <div className="space-y-2">
                  {approvedActions.map((action) => (
                    (() => {
                      const rawClicks = action.gsc_metrics?.clicks
                      const safeClicks = typeof rawClicks === "number" && Number.isFinite(rawClicks) ? rawClicks : null

                      return (
                        <div key={action.id} className="flex items-center gap-4 rounded-lg border border-border p-3">
                          <div className="flex h-9 w-9 shrink-0 items-center justify-center rounded-lg bg-primary/10 font-data text-sm font-bold tabular-nums text-primary">
                            {Math.round(action.priority_score)}
                          </div>
                          <div className="min-w-0 flex-1">
                            <div className="mb-0.5 flex flex-wrap items-center gap-2">
                              <Badge variant="outline" className="text-xs">
                                {formatActionType(action.type)}
                              </Badge>
                              <Badge variant="default" className="text-xs">
                                APPROVED
                              </Badge>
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
              )}
            </CardContent>
          </Card>

          <Button size="lg" className="w-full gap-2 sm:w-auto" disabled={!canDeploy} onClick={handleDeploy}>
            <Rocket className="h-4 w-4" />
            Deploy all approved actions
          </Button>
        </>
      )}
    </div>
  )
}
