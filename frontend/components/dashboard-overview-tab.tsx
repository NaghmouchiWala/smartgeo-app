"use client"

import { useEffect, useMemo, useState } from "react"
import { useRouter } from "next/navigation"
import { Card, CardContent, CardDescription, CardHeader, CardTitle } from "@/components/ui/card"
import { Badge } from "@/components/ui/badge"
import { Button } from "@/components/ui/button"
import { Progress } from "@/components/ui/progress"
import { fetchJSON } from "@/lib/api-client"
import { formatActionType } from "@/lib/constants"
import {
  AreaChart,
  Area,
  XAxis,
  YAxis,
  CartesianGrid,
  Tooltip as RechartsTooltip,
  ResponsiveContainer,
  BarChart,
  Bar,
  Cell,
  LabelList,
} from "recharts"
import { TrendingUp, Zap, CheckCircle2, FileText, ArrowRight, MousePointerClick, Eye, Info, Link2, SearchCheck } from "lucide-react"
import { Skeleton } from "@/components/ui/skeleton"
import { Tooltip, TooltipContent, TooltipProvider, TooltipTrigger } from "@/components/ui/tooltip"
import { MeasuredImpactSummaryCard, type MeasuredImpactState } from "@/components/measured-impact-summary-card"
import { SearchVisibilitySummaryCard, type SearchVisibilityState } from "@/components/search-visibility-summary-card"
import type { PrioritizedActionsResponse } from "@/lib/action-types"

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

interface OverviewStats {
  seo_health_score: number
  recommendation_metrics?: {
    pending_actions: number
    approved_actions: number
    applied_actions: number
    avg_priority_score: number
    ready_to_publish_actions?: number
    scheduled_actions?: number
    running_actions?: number
    blocked_reaudit_actions?: number
    blocked_quality_gate_actions?: number
    manual_review_actions?: number
  }
  project_search_metrics?: {
    total_clicks: number
    total_impressions: number
  }
  kpis: {
    pending_actions: number
    approved_actions: number
    applied_actions: number
    total_clicks: number
    total_impressions: number
    avg_priority_score: number
    ready_to_publish_actions?: number
    scheduled_actions?: number
    running_actions?: number
    blocked_reaudit_actions?: number
    blocked_quality_gate_actions?: number
    manual_review_actions?: number
  }
  traffic_trend: Array<{
    date: string
    clicks: number
    impressions: number
  }>
  issues_by_type: Array<{
    type: string
    count: number
  }>
  quick_wins: Array<{
    id: string
    url: string
    type: string
    priority_score: number
    potential_impact: string
  }>
  indexability_summary?: {
    blocked: number
    at_risk: number
    indexable: number
  }
  measured_impact?: MeasuredImpactState
  search_visibility?: SearchVisibilityState
}



function getLastSevenDays() {
  const days: Array<{ key: string; label: string }> = []
  const now = new Date()
  for (let i = 6; i >= 0; i -= 1) {
    const d = new Date(now)
    d.setDate(now.getDate() - i)
    const key = d.toISOString().slice(0, 10)
    const label = d.toLocaleDateString(undefined, { weekday: "short" })
    days.push({ key, label })
  }
  return days
}

export function DashboardOverviewTab({
  projectId,
  onActionClick,
  refreshTrigger = 0,
}: {
  projectId: string
  onActionClick?: (action: Action) => void
  refreshTrigger?: number
}) {
  const router = useRouter()
  const [topActions, setTopActions] = useState<Action[]>([])
  const [loading, setLoading] = useState(true)
  const [error, setError] = useState<string | null>(null)
  const [selectedTypeFilter, setSelectedTypeFilter] = useState<string | null>(null)
  const [overviewStats, setOverviewStats] = useState<OverviewStats | null>(null)

  useEffect(() => {
    const loadActions = async () => {
      try {
        setLoading(true)
        setError(null)

        const [topActionsRes, overviewRes] = await Promise.all([
          fetchJSON<PrioritizedActionsResponse>(
            `/projects/${projectId}/actions/prioritized`,
            {
              status: "PROPOSED",
              limit: 10,
              offset: 0,
              scan_scope: "latest_completed",
              ...(selectedTypeFilter ? { action_type: selectedTypeFilter } : {}),
            },
          ),
          fetchJSON<OverviewStats>(
            `/projects/${projectId}/stats/overview`,
          ),
        ])
        if (topActionsRes.error) {
          throw new Error(topActionsRes.error)
        }

        if (!overviewRes.error && overviewRes.data) {
          setOverviewStats(overviewRes.data)
        }

        setTopActions(topActionsRes.data?.items || [])
      } catch (err) {
        setError(err instanceof Error ? err.message : "Failed to load actions")
      } finally {
        setLoading(false)
      }
    }

    void loadActions()
  }, [projectId, refreshTrigger, selectedTypeFilter])

  const recommendationMetrics = overviewStats?.recommendation_metrics ?? overviewStats?.kpis
  const projectSearchMetrics = overviewStats?.project_search_metrics ?? overviewStats?.kpis
  const proposedCount = recommendationMetrics?.pending_actions ?? 0
  const approvedCount = recommendationMetrics?.approved_actions ?? 0
  const appliedCount = recommendationMetrics?.applied_actions ?? 0
  const readyToPublishCount = recommendationMetrics?.ready_to_publish_actions ?? approvedCount
  const blockedPublishCount =
    (recommendationMetrics?.blocked_reaudit_actions ?? 0)
    + (recommendationMetrics?.blocked_quality_gate_actions ?? 0)
    + (recommendationMetrics?.manual_review_actions ?? 0)
  const allActionsCount = proposedCount + approvedCount + appliedCount
  const avgPriority = recommendationMetrics?.avg_priority_score ?? 0
  const totalClicks = projectSearchMetrics?.total_clicks ?? 0
  const totalImpressions = projectSearchMetrics?.total_impressions ?? 0

  const healthScore = overviewStats?.seo_health_score ?? 0
  const healthScoreLoaded = overviewStats !== null
  const healthColorClass =
    healthScore >= 70 ? "text-green-600" : healthScore >= 40 ? "text-amber-600" : "text-red-600"
  const indexabilitySummary = overviewStats?.indexability_summary ?? null

  const trendData = useMemo(() => {
    const days = getLastSevenDays()
    const byDay = new Map<string, { clicks: number; impressions: number }>()
    days.forEach((day) => byDay.set(day.key, { clicks: 0, impressions: 0 }))

    overviewStats?.traffic_trend?.forEach((point) => {
      const current = byDay.get(point.date)
      if (!current) return
      current.clicks = Number(point.clicks) || 0
      current.impressions = Number(point.impressions) || 0
      byDay.set(point.date, current)
    })

    return days.map((day) => ({
      day: day.label,
      clicks: byDay.get(day.key)?.clicks || 0,
      impressions: byDay.get(day.key)?.impressions || 0,
    }))
  }, [overviewStats])
  const hasTrendData = trendData.some((point) => point.clicks > 0 || point.impressions > 0)
  const gscConnected = overviewStats?.search_visibility?.gsc_connected === true || totalImpressions > 0 || totalClicks > 0

  const actionsByType = useMemo(() => {
    return (overviewStats?.issues_by_type || [])
      .map((entry) => ({ type: entry.type, label: formatActionType(entry.type), count: entry.count }))
      .sort((a, b) => b.count - a.count)
      .slice(0, 5)
  }, [overviewStats?.issues_by_type])

  const maxTypeCount = Math.max(2, ...actionsByType.map((type) => type.count), 1) + 1

  const makeIntTicks = (max: number) => Array.from({ length: max + 1 }, (_, i) => i)

  const typeTicks = makeIntTicks(maxTypeCount)

  const displayedTopActions = topActions

  const totalTypeCount = actionsByType.reduce((sum, actionType) => sum + actionType.count, 0)
  const concentrationRate = totalTypeCount > 0 && actionsByType[0]
    ? Math.round((actionsByType[0].count / totalTypeCount) * 100)
    : 0
  const topTypeLabel = actionsByType[0]?.label ?? "-"

  if (error) {
    return (
      <div className="rounded-lg border border-destructive/20 bg-destructive/10 p-8">
        <p className="font-medium text-destructive">{error}</p>
      </div>
    )
  }

  const isTypeActive = (type: string) => selectedTypeFilter === type
  const toggleTypeFilter = (type: string) => {
    setSelectedTypeFilter((current) => (current === type ? null : type))
  }

  return (
    <div className="space-y-6 p-6">
      <div className="grid grid-cols-1 gap-4 sm:gap-6 md:grid-cols-2 lg:grid-cols-4">
        {loading ? (
          <Card className="row-span-2 md:col-span-2 lg:col-span-2">
            <CardContent className="flex min-h-50 items-center justify-center">
              <Skeleton className="h-32 w-32 rounded-full" />
            </CardContent>
          </Card>
        ) : (
          <Card className="row-span-2 md:col-span-2 lg:col-span-2">
            <CardHeader className="pb-2">
              <div className="flex items-center justify-between">
                <CardTitle className="text-sm font-medium text-muted-foreground">Site Health Score</CardTitle>
                <TooltipProvider>
                  <Tooltip>
                    <TooltipTrigger asChild>
                      <Info className="h-4 w-4 cursor-help text-muted-foreground/50 hover:text-muted-foreground" />
                    </TooltipTrigger>
                    <TooltipContent>
                      <p className="w-50 text-xs">Overall score based on technical SEO audit, performance, and best practices.</p>
                    </TooltipContent>
                  </Tooltip>
                </TooltipProvider>
              </div>
            </CardHeader>
            <CardContent className="flex flex-col items-center justify-center gap-4 pt-2">
              <div className="relative">
                <svg className="h-36 w-36 -rotate-90" viewBox="0 0 120 120">
                  <circle cx="60" cy="60" r="52" fill="none" strokeWidth="8" className="text-muted/30" stroke="currentColor" />
                  <circle
                    cx="60"
                    cy="60"
                    r="52"
                    fill="none"
                    strokeWidth="8"
                    strokeLinecap="round"
                    className={healthColorClass}
                    stroke="currentColor"
                    strokeDasharray={`${(healthScore / 100) * 327} 327`}
                  />
                </svg>
                <div className="absolute inset-0 flex flex-col items-center justify-center">
                  <span className={`text-4xl font-bold font-data ${healthScoreLoaded ? healthColorClass : "text-muted-foreground"}`}>
                    {healthScoreLoaded ? healthScore : "--"}
                  </span>
                  <span className="text-xs text-muted-foreground">/100</span>
                </div>
              </div>
              <p className="text-center text-sm leading-relaxed text-muted-foreground">
                {healthScore >= 70
                  ? "Your site health is strong. Keep momentum."
                  : healthScore >= 40
                    ? "There is room to improve. Start with top opportunities."
                    : "Major issues detected. Focus on urgent recommendations first."}
              </p>
              {indexabilitySummary ? (
                <div className="grid w-full grid-cols-3 gap-2">
                  <div className="rounded-md border border-rose-300 bg-rose-600/10 px-3 py-2 text-center">
                    <p className="text-[10px] font-medium uppercase tracking-wide text-rose-800">Blocked</p>
                    <p className="text-lg font-bold font-data text-rose-800">{indexabilitySummary.blocked}</p>
                  </div>
                  <div className="rounded-md border border-amber-200 bg-amber-500/10 px-3 py-2 text-center">
                    <p className="text-[10px] font-medium uppercase tracking-wide text-amber-800">At Risk</p>
                    <p className="text-lg font-bold font-data text-amber-700">{indexabilitySummary.at_risk}</p>
                  </div>
                  <div className="rounded-md border border-green-200 bg-green-500/10 px-3 py-2 text-center">
                    <p className="text-[10px] font-medium uppercase tracking-wide text-green-800">Indexable</p>
                    <p className="text-lg font-bold font-data text-green-700">{indexabilitySummary.indexable}</p>
                  </div>
                </div>
              ) : null}
            </CardContent>
          </Card>
        )}

        {loading ? (
          <>
            {[...Array(3)].map((_, i) => (
              <Card key={`kpi-skeleton-${i}`}>
                <CardHeader>
                  <Skeleton className="mb-2 h-4 w-24" />
                  <Skeleton className="h-8 w-16" />
                </CardHeader>
              </Card>
            ))}
          </>
        ) : (
          <>
            <Card>
              <CardHeader className="flex flex-row items-center justify-between space-y-0 pb-2">
                <div className="flex items-center gap-2">
                  <CardTitle className="text-sm font-medium">To Review</CardTitle>
                  <TooltipProvider>
                    <Tooltip>
                      <TooltipTrigger asChild>
                        <Info className="h-3.5 w-3.5 cursor-help text-muted-foreground/50 hover:text-muted-foreground" />
                      </TooltipTrigger>
                      <TooltipContent>
                        <p className="w-50 text-xs">Recommendations generated by the audit that need your verification.</p>
                      </TooltipContent>
                    </Tooltip>
                  </TooltipProvider>
                </div>
                <Zap className="h-4 w-4 text-primary" />
              </CardHeader>
              <CardContent>
                <div className="text-3xl font-bold font-data">{proposedCount}</div>
                <p className="text-xs text-muted-foreground">Waiting for your approval</p>
              </CardContent>
            </Card>

            <Card>
              <CardHeader className="flex flex-row items-center justify-between space-y-0 pb-2">
                <div className="flex items-center gap-2">
                  <CardTitle className="text-sm font-medium">Ready to Publish</CardTitle>
                  <TooltipProvider>
                    <Tooltip>
                      <TooltipTrigger asChild>
                        <Info className="h-3.5 w-3.5 cursor-help text-muted-foreground/50 hover:text-muted-foreground" />
                      </TooltipTrigger>
                      <TooltipContent>
                        <p className="w-56 text-xs">Approved recommendations that are currently eligible for one-click publish. Manual review, safety checks, re-audit, scheduled, and in-progress items are excluded.</p>
                      </TooltipContent>
                    </Tooltip>
                  </TooltipProvider>
                </div>
                <CheckCircle2 className="h-4 w-4 text-green-600" />
              </CardHeader>
              <CardContent>
                <div className="text-3xl font-bold font-data">{readyToPublishCount}</div>
                <p className="text-xs text-muted-foreground">
                  {blockedPublishCount > 0
                    ? `${blockedPublishCount} approved change${blockedPublishCount !== 1 ? "s are" : " is"} blocked by safety or review checks`
                    : "Eligible for one-click publish"}
                </p>
              </CardContent>
            </Card>

            <Card>
              <CardHeader className="flex flex-row items-center justify-between space-y-0 pb-2">
                <div className="flex items-center gap-2">
                  <CardTitle className="text-sm font-medium">Published</CardTitle>
                  <TooltipProvider>
                    <Tooltip>
                      <TooltipTrigger asChild>
                        <Info className="h-3.5 w-3.5 cursor-help text-muted-foreground/50 hover:text-muted-foreground" />
                      </TooltipTrigger>
                      <TooltipContent>
                        <p className="w-50 text-xs">Recommendations that have been successfully applied.</p>
                      </TooltipContent>
                    </Tooltip>
                  </TooltipProvider>
                </div>
                <TrendingUp className="h-4 w-4 text-primary" />
              </CardHeader>
              <CardContent>
                <div className="text-3xl font-bold font-data">{appliedCount}</div>
                <p className="text-xs text-muted-foreground">Already live on your site</p>
              </CardContent>
            </Card>
          </>
        )}

        {!loading ? (
          <>
            <Card>
              <CardHeader className="flex flex-row items-center justify-between space-y-0 pb-2">
                <div className="flex items-center gap-2">
                  <CardTitle className="text-sm font-medium">Potential Clicks</CardTitle>
                  <TooltipProvider>
                    <Tooltip>
                      <TooltipTrigger asChild>
                        <Info className="h-3.5 w-3.5 cursor-help text-muted-foreground/50 hover:text-muted-foreground" />
                      </TooltipTrigger>
                      <TooltipContent>
                        <p className="w-50 text-xs">Project-level search clicks from the connected GSC dataset.</p>
                      </TooltipContent>
                    </Tooltip>
                  </TooltipProvider>
                </div>
                <MousePointerClick className="h-4 w-4 text-primary" />
              </CardHeader>
              <CardContent>
                <div className="text-3xl font-bold font-data">{totalClicks.toLocaleString()}</div>
                <p className="text-xs text-muted-foreground">Project-wide search clicks</p>
              </CardContent>
            </Card>

            <Card>
              <CardHeader className="flex flex-row items-center justify-between space-y-0 pb-2">
                <div className="flex items-center gap-2">
                  <CardTitle className="text-sm font-medium">Potential Reach</CardTitle>
                  <TooltipProvider>
                    <Tooltip>
                      <TooltipTrigger asChild>
                        <Info className="h-3.5 w-3.5 cursor-help text-muted-foreground/50 hover:text-muted-foreground" />
                      </TooltipTrigger>
                      <TooltipContent>
                        <p className="w-50 text-xs">Project-level search impressions from the connected GSC dataset.</p>
                      </TooltipContent>
                    </Tooltip>
                  </TooltipProvider>
                </div>
                <Eye className="h-4 w-4 text-primary" />
              </CardHeader>
              <CardContent>
                <div className="text-3xl font-bold font-data">{totalImpressions.toLocaleString()}</div>
                <p className="text-xs text-muted-foreground">Project-wide search impressions</p>
              </CardContent>
            </Card>

            <Card>
              <CardHeader className="flex flex-row items-center justify-between space-y-0 pb-2">
                <div className="flex items-center gap-2">
                  <CardTitle className="text-sm font-medium">Average Impact</CardTitle>
                  <TooltipProvider>
                    <Tooltip>
                      <TooltipTrigger asChild>
                        <Info className="h-3.5 w-3.5 cursor-help text-muted-foreground/50 hover:text-muted-foreground" />
                      </TooltipTrigger>
                      <TooltipContent>
                        <p className="w-50 text-xs">Average recommendation priority score across the current latest-scan recommendation set.</p>
                      </TooltipContent>
                    </Tooltip>
                  </TooltipProvider>
                </div>
                <FileText className="h-4 w-4 text-primary" />
              </CardHeader>
              <CardContent>
                <div className="text-3xl font-bold font-data">{avgPriority}</div>
                <p className="text-xs text-muted-foreground">Average priority score across current recommendations</p>
              </CardContent>
            </Card>
          </>
        ) : null}
      </div>

      <MeasuredImpactSummaryCard
        loading={loading}
        impact={overviewStats?.measured_impact ?? null}
      />

      <SearchVisibilitySummaryCard
        loading={loading}
        projectId={projectId}
        snapshot={overviewStats?.search_visibility ?? null}
      />

      {!loading ? (
        <Card className="border-primary/20 bg-primary/5">
          <CardContent className="pt-4">
            <div className="flex flex-col gap-3 sm:flex-row sm:items-center sm:justify-between">
              <div className="grid gap-1 text-sm">
                <p className="font-medium">{concentrationRate}% of recommendations are in the leading fix category</p>
                <p className="text-muted-foreground">
                  Main opportunity type: <span className="font-medium text-foreground">{topTypeLabel}</span>
                </p>
              </div>
              {selectedTypeFilter ? (
                <Button variant="outline" size="sm" onClick={() => setSelectedTypeFilter(null)}>
                  Clear type filter
                </Button>
              ) : null}
            </div>
          </CardContent>
        </Card>
      ) : null}

      <div className="grid grid-cols-1 gap-6 lg:grid-cols-2">
        <Card>
          <CardHeader>
            <CardTitle>Visibility Trend</CardTitle>
            <CardDescription>Last 7 days of search impact from your recommendations</CardDescription>
          </CardHeader>
          <CardContent>
            {loading ? (
              <Skeleton className="h-64 w-full" />
            ) : !hasTrendData ? (
              <div className="flex min-h-[250px] flex-col justify-between rounded-2xl border border-dashed border-border bg-gradient-to-br from-background via-primary/5 to-background p-6">
                <div className="space-y-3">
                  <div className="inline-flex h-11 w-11 items-center justify-center rounded-2xl bg-primary/10 text-primary">
                    <SearchCheck className="h-5 w-5" />
                  </div>
                  <div className="space-y-2">
                    <h3 className="text-lg font-semibold text-foreground">
                      {gscConnected ? "Search data is connected, but this trend is still empty" : "Connect Google Search Console to populate this trend"}
                    </h3>
                    <p className="max-w-xl text-sm leading-6 text-muted-foreground">
                      {gscConnected
                        ? "SmartGEO needs synced Search Console history before it can chart impressions and clicks over the last 7 days."
                        : "This chart becomes useful once Search Console is connected and SmartGEO can import impressions and clicks for your project."}
                    </p>
                  </div>
                </div>

                <div className="mt-5 flex flex-col gap-3 sm:flex-row">
                  <Button
                    className="gap-2"
                    onClick={() => router.push("/dashboard?tab=connections", { scroll: false })}
                  >
                    {gscConnected ? "Open connections" : "Connect Search Console"}
                    <ArrowRight className="h-4 w-4" />
                  </Button>
                  <Button
                    variant="outline"
                    className="gap-2"
                    onClick={() => window.open("https://search.google.com/search-console", "_blank", "noopener,noreferrer")}
                  >
                    Open Search Console
                    <Link2 className="h-4 w-4" />
                  </Button>
                </div>
              </div>
            ) : (
              <ResponsiveContainer width="100%" height={250}>
                <AreaChart data={trendData}>
                  <defs>
                    <linearGradient id="fillClicks" x1="0" y1="0" x2="0" y2="1">
                      <stop offset="5%" stopColor="var(--chart-1)" stopOpacity={0.3} />
                      <stop offset="95%" stopColor="var(--chart-1)" stopOpacity={0} />
                    </linearGradient>
                    <linearGradient id="fillImpressions" x1="0" y1="0" x2="0" y2="1">
                      <stop offset="5%" stopColor="var(--chart-2)" stopOpacity={0.3} />
                      <stop offset="95%" stopColor="var(--chart-2)" stopOpacity={0} />
                    </linearGradient>
                  </defs>
                  <CartesianGrid strokeDasharray="3 3" />
                  <XAxis dataKey="day" />
                  <YAxis allowDecimals={false} />
                  <RechartsTooltip />
                  <Area type="monotone" dataKey="impressions" stroke="var(--chart-2)" fill="url(#fillImpressions)" strokeWidth={2} name="Impressions" />
                  <Area type="monotone" dataKey="clicks" stroke="var(--chart-1)" fill="url(#fillClicks)" strokeWidth={2} name="Clicks" />
                </AreaChart>
              </ResponsiveContainer>
            )}
          </CardContent>
        </Card>

        <Card>
          <CardHeader>
            <CardTitle>Top Fix Categories</CardTitle>
            <CardDescription>Click a category to filter recommended improvements</CardDescription>
          </CardHeader>
          <CardContent>
            {loading ? (
              <Skeleton className="h-64 w-full" />
            ) : (
              <ResponsiveContainer width="100%" height={250}>
                <BarChart data={actionsByType} layout="vertical" margin={{ left: 10, right: 20 }}>
                  <CartesianGrid strokeDasharray="3 3" />
                  <XAxis
                    type="number"
                    allowDecimals={false}
                    domain={[0, Math.max(1, maxTypeCount)]}
                    ticks={typeTicks}
                  />
                  <YAxis type="category" dataKey="label" width={170} tick={{ fontSize: 12 }} />
                  <RechartsTooltip formatter={(value: number) => [`${value} recommendations`, ""]} labelFormatter={(value) => `${value}`} />
                  <Bar
                    dataKey="count"
                    radius={[0, 6, 6, 0]}
                    cursor="pointer"
                    onClick={(entry) => {
                      if (entry?.type) {
                        toggleTypeFilter(entry.type)
                      }
                    }}
                  >
                    {actionsByType.map((entry, index) => (
                      <Cell
                        key={`type-cell-${entry.type}`}
                        fill={isTypeActive(entry.type) ? `var(--chart-${(index % 5) + 1})` : "var(--chart-3)"}
                        fillOpacity={isTypeActive(entry.type) ? 1 : 0.65}
                      />
                    ))}
                    <LabelList dataKey="count" position="right" className="fill-muted-foreground text-xs" />
                  </Bar>
                </BarChart>
              </ResponsiveContainer>
            )}
          </CardContent>
        </Card>
      </div>

      <Card>
        <CardHeader>
          <CardTitle>Top Opportunities</CardTitle>
          <CardDescription>
            {selectedTypeFilter
              ? `Filtered by ${formatActionType(selectedTypeFilter)}`
              : "Highest-impact recommendations to review now"}
          </CardDescription>
        </CardHeader>
        <CardContent>
          {loading ? (
            <div className="space-y-2">
              {[...Array(5)].map((_, i) => (
                <Skeleton key={i} className="h-10 w-full" />
              ))}
            </div>
          ) : displayedTopActions.length === 0 ? (
            <div className="rounded-md border border-border bg-muted/20 p-4 text-sm text-muted-foreground">
              {selectedTypeFilter
                ? `No opportunities of type "${formatActionType(selectedTypeFilter)}" were returned for the latest scan.`
                : "No opportunities yet. Run a site scan to generate recommendations."}
            </div>
          ) : (
            <div className="space-y-3">
              {displayedTopActions.slice(0, 5).map((action) => (
                <button
                  key={action.id}
                  onClick={() => onActionClick?.(action)}
                  className="flex w-full items-center gap-4 rounded-lg border border-border p-4 text-left transition-colors hover:bg-muted/50"
                >
                  <div
                    className={`flex h-10 w-10 shrink-0 items-center justify-center rounded-full text-sm font-bold ${
                      action.priority_score >= 85
                        ? "bg-red-500/10 text-red-600"
                        : action.priority_score >= 70
                          ? "bg-amber-500/10 text-amber-600"
                          : "bg-blue-500/10 text-blue-600"
                    }`}
                  >
                    {action.priority_score}
                  </div>

                  <div className="min-w-0 flex-1">
                    <div className="mb-1 flex items-center gap-2">
                      <Badge variant="outline" className="shrink-0 text-xs">
                        {formatActionType(action.type)}
                      </Badge>
                      <span className="truncate text-xs text-muted-foreground">{action.url.replace(/^https?:\/\//, "")}</span>
                    </div>
                    <p className="truncate text-sm text-muted-foreground">{action.rationale || "SEO improvement opportunity"}</p>
                  </div>

                  <ArrowRight className="h-4 w-4 shrink-0 text-muted-foreground" />
                </button>
              ))}
            </div>
          )}
        </CardContent>
      </Card>

      {!loading ? (
        <Card>
          <CardHeader>
            <CardTitle>Recommendation Progress</CardTitle>
            <CardDescription>Track review, approval, and publishing status</CardDescription>
          </CardHeader>
          <CardContent className="space-y-5">
            <div className="space-y-1.5">
              <div className="flex justify-between text-sm">
                <span className="text-muted-foreground">To review</span>
                <span className="font-semibold">{proposedCount}</span>
              </div>
              <Progress value={allActionsCount > 0 ? (proposedCount / allActionsCount) * 100 : 0} className="h-2" />
            </div>
            <div className="space-y-1.5">
              <div className="flex justify-between text-sm">
                <span className="text-muted-foreground">Ready to publish</span>
                <span className="font-semibold">{readyToPublishCount}</span>
              </div>
              <Progress value={allActionsCount > 0 ? (readyToPublishCount / allActionsCount) * 100 : 0} className="h-2" />
            </div>
            <div className="space-y-1.5">
              <div className="flex justify-between text-sm">
                <span className="text-muted-foreground">Published</span>
                <span className="font-semibold">{appliedCount}</span>
              </div>
              <Progress value={allActionsCount > 0 ? (appliedCount / allActionsCount) * 100 : 0} className="h-2" />
            </div>

            <div className="border-t border-border pt-2">
              <div className="flex justify-between text-sm">
                <span className="text-muted-foreground">Total recommendations</span>
                <span className="font-bold">{allActionsCount}</span>
              </div>
            </div>
          </CardContent>
        </Card>
      ) : null}
    </div>
  )
}
