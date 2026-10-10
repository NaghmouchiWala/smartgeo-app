"use client"

import { useEffect, useMemo, useState } from "react"
import { useRouter } from "next/navigation"
import { Card, CardContent, CardDescription, CardHeader, CardTitle } from "@/components/ui/card"
import { Badge } from "@/components/ui/badge"
import { fetchJSON } from "@/lib/api-client"
import { getGscStatus } from "@/lib/connections-api"
import type { GscStatus } from "@/lib/connections-types"
import { Button } from "@/components/ui/button"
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
import { TrendingUp, Eye, MousePointerClick, Target, ArrowRight, BadgeCheck, Link2, SearchCheck, ShieldAlert } from "lucide-react"

interface TrendPoint {
  week: string
  clicks: number
  impressions: number
  ctr: number
}

interface TopPagePoint {
  url: string
  shortUrl: string
  pageId: string
  clicks: number
  impressions: number
  ctr: string
}

interface OpportunityPoint {
  url: string
  current_ctr: number
  potential_ctr: number
  impressions: number
  current_clicks: number
  potential_clicks: number
}

interface PerformanceResponse {
  kpis: {
    avg_visibility: number
    total_clicks: number
    avg_ctr: number
    avg_position: number
  }
  weekly_performance: TrendPoint[]
  top_pages: Array<{
    url: string
    clicks: number
    impressions: number
  }>
  ctr_opportunities: OpportunityPoint[]
}

export function DashboardInsightsTab({ projectId }: { projectId: string }) {
  const router = useRouter()
  const [loading, setLoading] = useState(true)
  const [error, setError] = useState<string | null>(null)
  const [payload, setPayload] = useState<PerformanceResponse | null>(null)
  const [gscLoading, setGscLoading] = useState(true)
  const [gscStatus, setGscStatus] = useState<GscStatus>("NOT_CONNECTED")

  useEffect(() => {
    const loadPerformance = async () => {
      try {
        setLoading(true)
        setError(null)
        const res = await fetchJSON<PerformanceResponse>(`/projects/${projectId}/insights/performance`)
        if (res.error) throw new Error(res.error)
        setPayload(res.data)
      } catch (err) {
        setError(err instanceof Error ? err.message : "Failed to load performance insights")
      } finally {
        setLoading(false)
      }
    }

    void loadPerformance()
  }, [projectId])

  useEffect(() => {
    const loadGscStatus = async () => {
      try {
        setGscLoading(true)
        const response = await getGscStatus(projectId)
        setGscStatus(response.data?.status ?? "NOT_CONNECTED")
      } finally {
        setGscLoading(false)
      }
    }

    void loadGscStatus()
  }, [projectId])

  const topPages = useMemo<TopPagePoint[]>(() => {
    const rawPages = payload?.top_pages || []
    return rawPages.map((page, index) => {
      const impressions = Number(page.impressions || 0)
      const clicks = Number(page.clicks || 0)
      return {
        url: page.url || "/",
        shortUrl:
          (page.url || "/").replace(/https?:\/\/[^/]+/, "").substring(0, 25) ||
          (page.url || "/").replace(/^https?:\/\//, "").substring(0, 25) ||
          "/",
        pageId: `${index}-${page.url || "/"}`,
        clicks,
        impressions,
        ctr: impressions > 0 ? ((clicks / impressions) * 100).toFixed(1) : "0",
      }
    })
  }, [payload])

  if (error) {
    return (
      <div className="p-6">
        <div className="rounded-lg border border-destructive/20 bg-destructive/10 p-8">
          <p className="font-medium text-destructive">Error: {error}</p>
        </div>
      </div>
    )
  }

  const totalImpressions = Number(payload?.kpis?.avg_visibility || 0) > 0
    ? Math.round((Number(payload?.kpis?.avg_visibility || 0) * Math.max(topPages.length, 1)) / 100 * 100)
    : topPages.reduce((sum, page) => sum + page.impressions, 0)
  const totalClicks = Number(payload?.kpis?.total_clicks || 0)
  const avgCtr = Number(payload?.kpis?.avg_ctr || 0).toFixed(2)
  const avgPosition = Number(payload?.kpis?.avg_position || 0).toFixed(1)
  const weeklyTrend = payload?.weekly_performance || []
  const opportunities = payload?.ctr_opportunities || []
  const showGscConnectionState = !loading && !gscLoading && gscStatus !== "CONNECTED"
  const gscStateTone =
    gscStatus === "ERROR" || gscStatus === "REVOKED" || gscStatus === "EXPIRED"
      ? {
          badge: "Connection needs attention",
          title: "Reconnect Google Search Console to restore live performance data",
          description:
            "SmartGEO can already analyze pages and generate actions, but search performance stays incomplete until Search Console is connected again.",
          accent: "from-[var(--warn-bg)] via-[var(--s-card)] to-[var(--s-card)]",
          border: "border-[var(--warn-line)]",
          badgeClassName: "tone-warn",
          iconClassName: "bg-[var(--warn-bg)] text-[var(--warn)] ring-[var(--warn-line)]",
          Icon: ShieldAlert,
          cta: "Review connection",
        }
      : {
          badge: "Google Search Console not connected",
          title: "Connect Google Search Console to unlock real search performance",
          description:
            "Bring in impressions, clicks, CTR, and top-performing pages so this dashboard shows actual search visibility instead of placeholders.",
          accent: "from-[var(--info-bg)] via-[var(--s-card)] to-[var(--s-card)]",
          border: "border-[var(--info-line)]",
          badgeClassName: "tone-info",
          iconClassName: "bg-[var(--info-bg)] text-[var(--info)] ring-[var(--info-line)]",
          Icon: SearchCheck,
          cta: "Connect Search Console",
        }

  if (showGscConnectionState) {
    const Icon = gscStateTone.Icon

    return (
      <div className="space-y-6 p-6">
        <Card className={`overflow-hidden ${gscStateTone.border}`}>
          <CardContent className="p-0">
            <div className={`grid gap-0 lg:grid-cols-[minmax(0,1.4fr)_320px] bg-gradient-to-br ${gscStateTone.accent}`}>
              <div className="space-y-6 p-8 lg:p-10">
                <Badge variant="outline" className={`w-fit px-3 py-1 text-[11px] font-semibold uppercase tracking-[0.18em] ${gscStateTone.badgeClassName}`}>
                  {gscStateTone.badge}
                </Badge>

                <div className="max-w-2xl space-y-3">
                  <h2 className="text-2xl font-semibold tracking-tight text-foreground lg:text-[2rem]">
                    {gscStateTone.title}
                  </h2>
                  <p className="max-w-xl text-sm leading-6 text-muted-foreground lg:text-[15px]">
                    {gscStateTone.description}
                  </p>
                </div>

                <div className="flex flex-col gap-3 sm:flex-row">
                  <Button
                    size="lg"
                    className="gap-2"
                    onClick={() => router.push("/dashboard?tab=connections", { scroll: false })}
                  >
                    {gscStateTone.cta}
                    <ArrowRight className="h-4 w-4" />
                  </Button>
                  <Button
                    size="lg"
                    variant="outline"
                    className="gap-2 border-hair-2 bg-[rgb(var(--c-body)/0.6)]"
                    onClick={() => window.open("https://search.google.com/search-console", "_blank", "noopener,noreferrer")}
                  >
                    Open Search Console
                    <Link2 className="h-4 w-4" />
                  </Button>
                </div>

                <div className="grid gap-3 pt-2 sm:grid-cols-3">
                  <div className="rounded-2xl border border-hair bg-[rgb(var(--c-body)/0.8)] p-4">
                    <p className="text-xs font-semibold uppercase tracking-[0.16em] text-muted-foreground">Audience reach</p>
                    <p className="mt-2 text-sm text-foreground">Import real impressions across your indexed pages.</p>
                  </div>
                  <div className="rounded-2xl border border-hair bg-[rgb(var(--c-body)/0.8)] p-4">
                    <p className="text-xs font-semibold uppercase tracking-[0.16em] text-muted-foreground">Click opportunities</p>
                    <p className="mt-2 text-sm text-foreground">Find pages with visibility but weak CTR before traffic is lost.</p>
                  </div>
                  <div className="rounded-2xl border border-hair bg-[rgb(var(--c-body)/0.8)] p-4">
                    <p className="text-xs font-semibold uppercase tracking-[0.16em] text-muted-foreground">Page-level insights</p>
                    <p className="mt-2 text-sm text-foreground">See which URLs actually win search clicks and momentum.</p>
                  </div>
                </div>
              </div>

              <div className="border-t border-hair bg-[rgb(var(--c-body)/0.85)] p-8 lg:border-l lg:border-t-0 lg:p-10">
                <div className="rounded-3xl border border-hair bg-[var(--s-card)] p-6">
                  <div className={`inline-flex h-14 w-14 items-center justify-center rounded-2xl ring-1 ${gscStateTone.iconClassName}`}>
                    <Icon className="h-7 w-7" />
                  </div>
                  <h3 className="mt-5 text-lg font-semibold text-foreground">What unlocks once connected</h3>
                  <ul className="mt-4 space-y-3 text-sm text-muted-foreground">
                    <li className="flex items-start gap-3">
                      <BadgeCheck className="mt-0.5 h-4 w-4 text-ok" />
                      Weekly traffic trends based on real Google Search Console data
                    </li>
                    <li className="flex items-start gap-3">
                      <BadgeCheck className="mt-0.5 h-4 w-4 text-ok" />
                      Top pages ranked by impressions, clicks, and click-through rate
                    </li>
                    <li className="flex items-start gap-3">
                      <BadgeCheck className="mt-0.5 h-4 w-4 text-ok" />
                      CTR opportunities prioritized from actual search demand
                    </li>
                  </ul>
                </div>
              </div>
            </div>
          </CardContent>
        </Card>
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
                <CardTitle className="text-sm font-medium">Audience Reach</CardTitle>
                <Eye className="h-4 w-4 text-chrome-dim" />
              </CardHeader>
              <CardContent>
                <div className="text-3xl font-bold font-data tabular">{totalImpressions.toLocaleString()}</div>
                <p className="mt-1 text-xs text-muted-foreground">Total times your pages appeared</p>
              </CardContent>
            </Card>

            <Card>
              <CardHeader className="flex flex-row items-center justify-between space-y-0 pb-2">
                <CardTitle className="text-sm font-medium">Visits from Search</CardTitle>
                <MousePointerClick className="h-4 w-4 text-chrome-dim" />
              </CardHeader>
              <CardContent>
                <div className="text-3xl font-bold font-data tabular">{totalClicks.toLocaleString()}</div>
                <p className="mt-1 text-xs text-muted-foreground">Estimated clicks from search</p>
              </CardContent>
            </Card>

            <Card>
              <CardHeader className="flex flex-row items-center justify-between space-y-0 pb-2">
                <CardTitle className="text-sm font-medium">Click Rate</CardTitle>
                <TrendingUp className="h-4 w-4 text-chrome-dim" />
              </CardHeader>
              <CardContent>
                <div className="text-3xl font-bold font-data tabular">{avgCtr}%</div>
                <p className="mt-1 text-xs text-muted-foreground">How often impressions become visits</p>
              </CardContent>
            </Card>

            <Card>
              <CardHeader className="flex flex-row items-center justify-between space-y-0 pb-2">
                <CardTitle className="text-sm font-medium">Average Rank</CardTitle>
                <Target className="h-4 w-4 text-chrome-dim" />
              </CardHeader>
              <CardContent>
                <div className="text-3xl font-bold font-data tabular">{avgPosition}</div>
                <p className="mt-1 text-xs text-muted-foreground">Average position in search results</p>
              </CardContent>
            </Card>
          </>
        )}
      </div>

      <div className="grid grid-cols-1 gap-6 lg:grid-cols-2">
        <Card>
          <CardHeader>
            <CardTitle className="text-base">Performance Trend</CardTitle>
            <CardDescription>Weekly trend of visibility and clicks</CardDescription>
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
                  <CartesianGrid strokeDasharray="3 3" className="stroke-[rgb(var(--c-fg)/0.07)]" />
                  <XAxis dataKey="week" tick={{ fontSize: 12 }} />
                  <YAxis tick={{ fontSize: 12 }} allowDecimals={false} />
                  <Tooltip
                    contentStyle={{
                      backgroundColor: "var(--s-raised-hi)",
                      borderColor: "var(--hair-2)",
                      borderRadius: "var(--r-2)",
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
            <CardTitle className="text-base">Top Pages by Reach</CardTitle>
            <CardDescription>Pages getting the most visibility in search</CardDescription>
          </CardHeader>
          <CardContent>
            {loading ? (
              <Skeleton className="h-64 w-full" />
            ) : (
              <ResponsiveContainer width="100%" height={280}>
                <BarChart data={topPages} layout="vertical" margin={{ left: 5, right: 20 }}>
                  <CartesianGrid strokeDasharray="3 3" className="stroke-[rgb(var(--c-fg)/0.07)]" />
                  <XAxis type="number" tick={{ fontSize: 11 }} allowDecimals={false} />
                  <YAxis type="category" dataKey="shortUrl" width={120} tick={{ fontSize: 11 }} />
                  <Tooltip
                    contentStyle={{
                      backgroundColor: "var(--s-raised-hi)",
                      borderColor: "var(--hair-2)",
                      borderRadius: "var(--r-2)",
                      fontSize: "12px",
                    }}
                  />
                  <Legend />
                  <Bar dataKey="clicks" fill="var(--chart-1)" name="Clicks" radius={[0, 4, 4, 0]} />
                  <Bar dataKey="impressions" fill="var(--chart-2)" name="Impressions" radius={[0, 4, 4, 0]} />
                </BarChart>
              </ResponsiveContainer>
            )}
          </CardContent>
        </Card>
      </div>

      <Card>
        <CardHeader>
          <CardTitle className="text-base">Click Growth Opportunities</CardTitle>
          <CardDescription>Pages with strong visibility and room to win more clicks</CardDescription>
        </CardHeader>
        <CardContent>
          {loading ? (
            <div className="space-y-2">
              {[...Array(5)].map((_, i) => (
                <Skeleton key={i} className="h-12 w-full" />
              ))}
            </div>
          ) : opportunities.length === 0 ? (
            <div className="rounded-lg border border-dashed border-hair-2 bg-[var(--s-sunken)] p-8 text-center text-sm text-muted-foreground">
              No click opportunities found yet. Sync Search Console data to discover opportunities.
            </div>
          ) : (
            <div className="overflow-x-auto">
              <table className="w-full text-sm">
                <thead>
                  <tr className="th-label border-b border-hair-2">
                    <th className="px-2 py-3 text-left">URL</th>
                    <th className="px-2 py-3 text-center">Impressions</th>
                    <th className="px-2 py-3 text-center">Clicks</th>
                    <th className="px-2 py-3 text-center">CTR</th>
                    <th className="px-2 py-3 text-center">Potential</th>
                  </tr>
                </thead>
                <tbody>
                  {opportunities.map((page) => {
                    const ctrNum = Number(page.current_ctr || 0)
                    return (
                      <tr key={`${page.url}-${page.current_ctr}`} className="border-b border-hair transition-colors duration-[240ms] ease-[var(--e-out-quart)] hover:bg-[rgb(var(--c-fg)/0.03)]">
                        <td className="max-w-xs truncate px-2 py-3 font-data text-xs text-ink-3" title={page.url}>
                          {String(page.url || "").replace(/^https?:\/\//, "")}
                        </td>
                        <td className="px-2 py-3 text-center font-semibold tabular">{Number(page.impressions || 0).toLocaleString()}</td>
                        <td className="px-2 py-3 text-center tabular">{Number(page.current_clicks || 0).toLocaleString()}</td>
                        <td className="px-2 py-3 text-center font-semibold tabular">{ctrNum.toFixed(1)}%</td>
                        <td className="px-2 py-3 text-center">
                          <Badge
                            variant="outline"
                            className={`text-xs ${
                              ctrNum < 3
                                ? "tone-bad"
                                : ctrNum < 6
                                  ? "tone-warn"
                                  : "tone-ok"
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
