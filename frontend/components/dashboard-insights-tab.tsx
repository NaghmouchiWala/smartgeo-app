"use client"

import { useEffect, useMemo, useState } from "react"
import { Card, CardContent, CardDescription, CardHeader, CardTitle } from "@/components/ui/card"
import { Badge } from "@/components/ui/badge"
import { fetchJSON } from "@/lib/api-client"
import {
  BarChart,
  Bar,
  XAxis,
  YAxis,
  CartesianGrid,
  Tooltip,
  Legend,
  ResponsiveContainer,
  AreaChart,
  Area,
} from "recharts"
import { Skeleton } from "@/components/ui/skeleton"
import { TrendingUp, Eye, MousePointerClick, Target } from "lucide-react"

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
}

interface ActionsResponse {
  items: Action[]
  total?: number
}

function getLastFourWeekBuckets() {
  const now = new Date()
  const weeks: { key: string; label: string; start: Date; end: Date }[] = []

  for (let i = 3; i >= 0; i -= 1) {
    const end = new Date(now)
    end.setDate(now.getDate() - i * 7)
    end.setHours(23, 59, 59, 999)

    const start = new Date(end)
    start.setDate(end.getDate() - 6)
    start.setHours(0, 0, 0, 0)

    weeks.push({
      key: start.toISOString().slice(0, 10),
      label: `Week ${4 - i}`,
      start,
      end,
    })
  }

  return weeks
}

export function DashboardInsightsTab({ projectId }: { projectId: string }) {
  const [actions, setActions] = useState<Action[]>([])
  const [loading, setLoading] = useState(true)
  const [error, setError] = useState<string | null>(null)

  useEffect(() => {
    const loadActions = async () => {
      try {
        setLoading(true)
        setError(null)
        const scopedAllRes = await fetchJSON<ActionsResponse>(
          `/projects/${projectId}/actions/prioritized`,
          {
            status: "ALL",
            limit: 100,
            offset: 0,
          },
        )
        if (scopedAllRes.error) throw new Error(scopedAllRes.error)
        setActions(scopedAllRes.data?.items || [])
      } catch (err) {
        setError(err instanceof Error ? err.message : "Failed to load insights")
      } finally {
        setLoading(false)
      }
    }

    void loadActions()
  }, [projectId])

  const totalImpressions = actions.reduce((sum, action) => sum + (action.gsc_metrics?.impressions || 0), 0)
  const totalClicks = actions.reduce((sum, action) => sum + (action.gsc_metrics?.clicks || 0), 0)
  const avgCTR = totalImpressions > 0 ? ((totalClicks / totalImpressions) * 100).toFixed(2) : "0.00"

  const avgPosition = useMemo(() => {
    const positions = actions
      .map((action) => action.gsc_metrics?.position)
      .filter((position): position is number => typeof position === "number" && position > 0)

    if (!positions.length) return "0.0"
    return (positions.reduce((sum, position) => sum + position, 0) / positions.length).toFixed(1)
  }, [actions])

  const weeklyTrend = useMemo(() => {
    const buckets = getLastFourWeekBuckets().map((week) => ({
      ...week,
      clicks: 0,
      impressions: 0,
    }))

    actions.forEach((action) => {
      const date = new Date(action.updated_at)
      const bucket = buckets.find((week) => date >= week.start && date <= week.end)
      if (!bucket) return
      bucket.clicks += action.gsc_metrics?.clicks || 0
      bucket.impressions += action.gsc_metrics?.impressions || 0
    })

    return buckets.map((bucket) => ({
      week: bucket.label,
      clicks: bucket.clicks,
      impressions: bucket.impressions,
      ctr: bucket.impressions > 0 ? Number(((bucket.clicks / bucket.impressions) * 100).toFixed(1)) : 0,
    }))
  }, [actions])

  const topPages = useMemo(() => {
    const pageMap = new Map<string, { url: string; clicks: number; impressions: number; pageId: string }>()

    actions.forEach((action) => {
      const key = action.url || action.page_id
      if (!pageMap.has(key)) {
        pageMap.set(key, {
          url: action.url || action.page_id,
          clicks: 0,
          impressions: 0,
          pageId: action.page_id,
        })
      }
      const page = pageMap.get(key)
      if (!page) return
      page.clicks += action.gsc_metrics?.clicks || 0
      page.impressions += action.gsc_metrics?.impressions || 0
    })

    return Array.from(pageMap.values())
      .map((data) => ({
        url: data.url,
        shortUrl:
          data.url.replace(/https?:\/\/[^/]+/, "").substring(0, 25) ||
          data.url.replace(/^https?:\/\//, "").substring(0, 25) ||
          "/",
        pageId: data.pageId,
        clicks: data.clicks,
        impressions: data.impressions,
        ctr: data.impressions > 0 ? ((data.clicks / data.impressions) * 100).toFixed(1) : "0",
      }))
      .sort((a, b) => b.impressions - a.impressions)
      .slice(0, 6)
  }, [actions])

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
      <div className="grid grid-cols-1 gap-4 sm:grid-cols-2 lg:grid-cols-4">
        {loading ? (
          [...Array(4)].map((_, i) => (
            <Card key={i}>
              <CardHeader>
                <Skeleton className="mb-2 h-4 w-24" />
                <Skeleton className="h-8 w-16" />
              </CardHeader>
            </Card>
          ))
        ) : (
          <>
            <Card>
              <CardHeader className="flex flex-row items-center justify-between space-y-0 pb-2">
                <CardTitle className="text-sm font-medium">Search Visibility</CardTitle>
                <Eye className="h-4 w-4 text-chart-1" />
              </CardHeader>
              <CardContent>
                <div className="text-3xl font-bold">{totalImpressions.toLocaleString()}</div>
                <p className="mt-1 text-xs text-muted-foreground">Total impressions</p>
              </CardContent>
            </Card>

            <Card>
              <CardHeader className="flex flex-row items-center justify-between space-y-0 pb-2">
                <CardTitle className="text-sm font-medium">Organic Clicks</CardTitle>
                <MousePointerClick className="h-4 w-4 text-chart-2" />
              </CardHeader>
              <CardContent>
                <div className="text-3xl font-bold">{totalClicks.toLocaleString()}</div>
                <p className="mt-1 text-xs text-muted-foreground">Total clicks</p>
              </CardContent>
            </Card>

            <Card>
              <CardHeader className="flex flex-row items-center justify-between space-y-0 pb-2">
                <CardTitle className="text-sm font-medium">Avg CTR</CardTitle>
                <TrendingUp className="h-4 w-4 text-chart-3" />
              </CardHeader>
              <CardContent>
                <div className="text-3xl font-bold">{avgCTR}%</div>
                <p className="mt-1 text-xs text-muted-foreground">Click-through rate</p>
              </CardContent>
            </Card>

            <Card>
              <CardHeader className="flex flex-row items-center justify-between space-y-0 pb-2">
                <CardTitle className="text-sm font-medium">Avg Position</CardTitle>
                <Target className="h-4 w-4 text-chart-4" />
              </CardHeader>
              <CardContent>
                <div className="text-3xl font-bold">{avgPosition}</div>
                <p className="mt-1 text-xs text-muted-foreground">Google rank</p>
              </CardContent>
            </Card>
          </>
        )}
      </div>

      <div className="grid grid-cols-1 gap-6 lg:grid-cols-2">
        <Card>
          <CardHeader>
            <CardTitle className="text-base">Performance Trend</CardTitle>
            <CardDescription>Clicks and CTR over the last 4 weeks</CardDescription>
          </CardHeader>
          <CardContent>
            {loading ? (
              <Skeleton className="h-64 w-full" />
            ) : (
              <ResponsiveContainer width="100%" height={280}>
                <AreaChart data={weeklyTrend}>
                  <defs>
                    <linearGradient id="insightsClicks" x1="0" y1="0" x2="0" y2="1">
                      <stop offset="5%" stopColor="var(--chart-1)" stopOpacity={0.3} />
                      <stop offset="95%" stopColor="var(--chart-1)" stopOpacity={0} />
                    </linearGradient>
                  </defs>
                  <CartesianGrid strokeDasharray="3 3" className="stroke-border" />
                  <XAxis dataKey="week" tick={{ fontSize: 12 }} />
                  <YAxis tick={{ fontSize: 12 }} allowDecimals={false} />
                  <Tooltip
                    contentStyle={{
                      backgroundColor: "var(--background)",
                      borderColor: "var(--border)",
                      borderRadius: "8px",
                      fontSize: "12px",
                    }}
                    labelStyle={{ fontWeight: 600 }}
                  />
                  <Legend />
                  <Area type="monotone" dataKey="clicks" stroke="var(--chart-1)" fill="url(#insightsClicks)" strokeWidth={2} name="Clicks" />
                </AreaChart>
              </ResponsiveContainer>
            )}
          </CardContent>
        </Card>

        <Card>
          <CardHeader>
            <CardTitle className="text-base">Top Pages by Impressions</CardTitle>
            <CardDescription>Pages with highest search visibility</CardDescription>
          </CardHeader>
          <CardContent>
            {loading ? (
              <Skeleton className="h-64 w-full" />
            ) : (
              <ResponsiveContainer width="100%" height={280}>
                <BarChart data={topPages} layout="vertical" margin={{ left: 5, right: 20 }}>
                  <CartesianGrid strokeDasharray="3 3" className="stroke-border" />
                  <XAxis type="number" tick={{ fontSize: 11 }} allowDecimals={false} />
                  <YAxis type="category" dataKey="shortUrl" width={120} tick={{ fontSize: 11 }} />
                  <Tooltip
                    contentStyle={{
                      backgroundColor: "var(--background)",
                      borderColor: "var(--border)",
                      borderRadius: "8px",
                      fontSize: "12px",
                    }}
                  />
                  <Legend />
                  <Bar dataKey="clicks" fill="var(--chart-1)" name="Clicks" radius={[0, 4, 4, 0]} />
                  <Bar dataKey="impressions" fill="var(--chart-3)" name="Impressions" radius={[0, 4, 4, 0]} />
                </BarChart>
              </ResponsiveContainer>
            )}
          </CardContent>
        </Card>
      </div>

      <Card>
        <CardHeader>
          <CardTitle className="text-base">CTR Opportunity</CardTitle>
          <CardDescription>
            Pages with high impressions and room for click-through improvement
          </CardDescription>
        </CardHeader>
        <CardContent>
          {loading ? (
            <div className="space-y-2">
              {[...Array(5)].map((_, i) => (
                <Skeleton key={i} className="h-12 w-full" />
              ))}
            </div>
          ) : (
            <div className="overflow-x-auto">
              <table className="w-full text-sm">
                <thead>
                  <tr className="border-b border-border text-xs font-medium uppercase text-muted-foreground">
                    <th className="px-2 py-3 text-left">URL</th>
                    <th className="px-2 py-3 text-center">Impressions</th>
                    <th className="px-2 py-3 text-center">Clicks</th>
                    <th className="px-2 py-3 text-center">CTR</th>
                    <th className="px-2 py-3 text-center">Potential</th>
                  </tr>
                </thead>
                <tbody>
                  {topPages.map((page) => {
                    const ctrNum = Number(page.ctr)
                    return (
                      <tr key={page.pageId} className="border-b border-border transition-colors hover:bg-muted/30">
                        <td
                          className="max-w-xs truncate px-2 py-3 font-mono text-xs text-muted-foreground"
                          title={page.url}
                        >
                          {page.url.replace(/^https?:\/\//, "")}
                        </td>
                        <td className="px-2 py-3 text-center font-semibold">{page.impressions.toLocaleString()}</td>
                        <td className="px-2 py-3 text-center">{page.clicks.toLocaleString()}</td>
                        <td className="px-2 py-3 text-center font-semibold">{page.ctr}%</td>
                        <td className="px-2 py-3 text-center">
                          <Badge
                            variant="outline"
                            className={`text-xs ${
                              ctrNum < 3
                                ? "border-red-300 bg-red-50 text-red-700"
                                : ctrNum < 6
                                  ? "border-amber-300 bg-amber-50 text-amber-700"
                                  : "border-green-300 bg-green-50 text-green-700"
                            }`}
                          >
                            {ctrNum < 3 ? "High" : ctrNum < 6 ? "Medium" : "Low"}
                          </Badge>
                        </td>
                      </tr>
                    )
                  })}
                </tbody>
              </table>
            </div>
          )}
        </CardContent>
      </Card>
    </div>
  )
}
