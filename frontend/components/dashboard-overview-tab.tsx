"use client"

import { useEffect, useMemo, useState } from "react"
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
import { TrendingUp, Zap, CheckCircle2, FileText, ArrowRight, MousePointerClick, Eye, Info } from "lucide-react"
import { Skeleton } from "@/components/ui/skeleton"
import { Tooltip, TooltipContent, TooltipProvider, TooltipTrigger } from "@/components/ui/tooltip"
import { MeasuredImpactSummaryCard, type MeasuredImpactState } from "@/components/measured-impact-summary-card"
import { SearchVisibilitySummaryCard, type SearchVisibilityState } from "@/components/search-visibility-summary-card"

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
  kpis: {
    pending_actions: number
    approved_actions: number
    applied_actions: number
    total_clicks: number
    total_impressions: number
    avg_priority_score: number
  }
  traffic_trend: Array<{
    date: string
    clicks: number
    impressions: number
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
  const [proposedActions, setProposedActions] = useState<Action[]>([])
  const [approvedActions, setApprovedActions] = useState<Action[]>([])
  const [appliedActions, setAppliedActions] = useState<Action[]>([])
  const [loading, setLoading] = useState(true)
  const [error, setError] = useState<string | null>(null)
  const [selectedTypeFilter, setSelectedTypeFilter] = useState<string | null>(null)
  const [overviewStats, setOverviewStats] = useState<OverviewStats | null>(null)

  useEffect(() => {
    const loadActions = async () => {
      try {
        setLoading(true)
        setError(null)

        const [scopedAllRes, overviewRes] = await Promise.all([
          fetchJSON<ActionsResponse>(
            `/projects/${projectId}/actions/prioritized`,
            {
              status: "ALL",
              limit: 2000,
              offset: 0,
            },
          ),
          fetchJSON<OverviewStats>(
            `/projects/${projectId}/stats/overview`,
          ),
        ])
        if (scopedAllRes.error) {
          throw new Error(scopedAllRes.error)
        }

        if (!overviewRes.error && overviewRes.data) {
          setOverviewStats(overviewRes.data)
        }

        const allItems = scopedAllRes.data?.items || []
        setProposedActions(allItems.filter((item) => item.status === "PROPOSED"))
        setApprovedActions(allItems.filter((item) => item.status === "APPROVED"))
        setAppliedActions(allItems.filter((item) => item.status === "APPLIED"))
      } catch (err) {
        setError(err instanceof Error ? err.message : "Failed to load actions")
      } finally {
        setLoading(false)
      }
    }

    void loadActions()
  }, [projectId, refreshTrigger])

  const allActions = useMemo(
    () =>
      [...proposedActions, ...approvedActions, ...appliedActions].map((action) => ({
        ...action,
        priority_score: Number(action.priority_score) || 0,
      })),
    [approvedActions, appliedActions, proposedActions],
  )

  const avgPriority =
    allActions.length > 0
      ? Math.round(allActions.reduce((sum, action) => sum + action.priority_score, 0) / allActions.length)
      : 0

  const pagesCovered = new Set(allActions.map((action) => action.page_id)).size
  const totalClicks = overviewStats?.kpis.total_clicks ?? 0
  const totalImpressions = overviewStats?.kpis.total_impressions ?? 0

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

  const priorityDistribution = useMemo(
    () => [
      { range: "0-10", count: allActions.filter((action) => action.priority_score < 10).length },
      {
        range: "10-20",
        count: allActions.filter((action) => action.priority_score >= 10 && action.priority_score < 20).length,
      },
      {
        range: "20-40",
        count: allActions.filter((action) => action.priority_score >= 20 && action.priority_score < 40).length,
      },
      {
        range: "40-60",
        count: allActions.filter((action) => action.priority_score >= 40 && action.priority_score < 60).length,
      },
      {
        range: "60-80",
        count: allActions.filter((action) => action.priority_score >= 60 && action.priority_score < 80).length,
      },
      { range: "80-100", count: allActions.filter((action) => action.priority_score >= 80).length },
    ],
    [allActions],
  )

  const actionsByType = useMemo(() => {
    const typeMap = new Map<string, number>()
    allActions.forEach((action) => {
      typeMap.set(action.type, (typeMap.get(action.type) || 0) + 1)
    })

    return Array.from(typeMap.entries())
      .map(([type, count]) => ({ type, label: formatActionType(type), count }))
      .sort((a, b) => b.count - a.count)
      .slice(0, 5)
  }, [allActions])

  const maxPriorityCount = Math.max(2, ...priorityDistribution.map((distribution) => distribution.count), 1) + 1
  const maxTypeCount = Math.max(2, ...actionsByType.map((type) => type.count), 1) + 1

  const makeIntTicks = (max: number) => Array.from({ length: max + 1 }, (_, i) => i)

  const priorityTicks = makeIntTicks(maxPriorityCount)
  const typeTicks = makeIntTicks(maxTypeCount)

  const topActions = useMemo(
    () => [...proposedActions].sort((a, b) => b.priority_score - a.priority_score).slice(0, 10),
    [proposedActions],
  )

  const displayedTopActions = useMemo(() => {
    if (!selectedTypeFilter) {
      return topActions
    }
    return topActions.filter((action) => action.type === selectedTypeFilter)
  }, [selectedTypeFilter, topActions])

  const concentrationCount = priorityDistribution
    .filter((distribution) => distribution.range === "20-40" || distribution.range === "40-60")
    .reduce((sum, distribution) => sum + distribution.count, 0)

  const concentrationRate = allActions.length > 0 ? Math.round((concentrationCount / allActions.length) * 100) : 0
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
                <div className="text-3xl font-bold font-data">{proposedActions.length}</div>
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
                        <p className="w-50 text-xs">Recommendations you have approved but not yet applied to the site.</p>
                      </TooltipContent>
                    </Tooltip>
                  </TooltipProvider>
                </div>
                <CheckCircle2 className="h-4 w-4 text-green-600" />
              </CardHeader>
              <CardContent>
                <div className="text-3xl font-bold font-data">{approvedActions.length}</div>
                <p className="text-xs text-muted-foreground">Validated and ready to push live</p>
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
                <div className="text-3xl font-bold font-data">{appliedActions.length}</div>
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
                        <p className="w-50 text-xs">Estimated monthly clicks from pages that will be improved by these actions.</p>
                      </TooltipContent>
                    </Tooltip>
                  </TooltipProvider>
                </div>
                <MousePointerClick className="h-4 w-4 text-primary" />
              </CardHeader>
              <CardContent>
                <div className="text-3xl font-bold font-data">{totalClicks.toLocaleString()}</div>
                <p className="text-xs text-muted-foreground">Traffic tied to these recommendations</p>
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
                        <p className="w-50 text-xs">Total search impressions for pages affected by these recommendations.</p>
                      </TooltipContent>
                    </Tooltip>
                  </TooltipProvider>
                </div>
                <Eye className="h-4 w-4 text-primary" />
              </CardHeader>
              <CardContent>
                <div className="text-3xl font-bold font-data">{totalImpressions.toLocaleString()}</div>
                <p className="text-xs text-muted-foreground">Search exposure on impacted pages</p>
              </CardContent>
            </Card>

            <Card>
              <CardHeader className="flex flex-row items-center justify-between space-y-0 pb-2">
                <div className="flex items-center gap-2">
                  <CardTitle className="text-sm font-medium">Pages Impacted</CardTitle>
                  <TooltipProvider>
                    <Tooltip>
                      <TooltipTrigger asChild>
                        <Info className="h-3.5 w-3.5 cursor-help text-muted-foreground/50 hover:text-muted-foreground" />
                      </TooltipTrigger>
                      <TooltipContent>
                        <p className="w-50 text-xs">Number of unique pages that will be improved if all recommendations are applied.</p>
                      </TooltipContent>
                    </Tooltip>
                  </TooltipProvider>
                </div>
                <FileText className="h-4 w-4 text-primary" />
              </CardHeader>
              <CardContent>
                <div className="text-3xl font-bold font-data">{pagesCovered}</div>
                <p className="text-xs text-muted-foreground">Average impact score: <span className="font-data">{avgPriority}</span></p>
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
                <p className="font-medium">{concentrationRate}% of recommendations are medium impact (20-60)</p>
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
                ? `No opportunities of type "${formatActionType(selectedTypeFilter)}" found.`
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
                <span className="font-semibold">{proposedActions.length}</span>
              </div>
              <Progress value={allActions.length > 0 ? (proposedActions.length / allActions.length) * 100 : 0} className="h-2" />
            </div>
            <div className="space-y-1.5">
              <div className="flex justify-between text-sm">
                <span className="text-muted-foreground">Ready to publish</span>
                <span className="font-semibold">{approvedActions.length}</span>
              </div>
              <Progress value={allActions.length > 0 ? (approvedActions.length / allActions.length) * 100 : 0} className="h-2" />
            </div>
            <div className="space-y-1.5">
              <div className="flex justify-between text-sm">
                <span className="text-muted-foreground">Published</span>
                <span className="font-semibold">{appliedActions.length}</span>
              </div>
              <Progress value={allActions.length > 0 ? (appliedActions.length / allActions.length) * 100 : 0} className="h-2" />
            </div>

            <div className="border-t border-border pt-2">
              <div className="flex justify-between text-sm">
                <span className="text-muted-foreground">Total recommendations</span>
                <span className="font-bold">{allActions.length}</span>
              </div>
            </div>
          </CardContent>
        </Card>
      ) : null}
    </div>
  )
}
