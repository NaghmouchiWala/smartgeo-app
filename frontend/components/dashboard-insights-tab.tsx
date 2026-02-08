"use client"

import { useState, useEffect } from "react"
import { Card, CardContent, CardDescription, CardHeader, CardTitle } from "@/components/ui/card"
import { Badge } from "@/components/ui/badge"
import { fetchJSON } from "@/lib/api-client"
import { BarChart, Bar, XAxis, YAxis, CartesianGrid, Tooltip, Legend, ResponsiveContainer } from "recharts"
import { Skeleton } from "@/components/ui/skeleton"
import { TrendingUp, Eye, Mouse } from "lucide-react"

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

export function DashboardInsightsTab({ projectId }: { projectId: string }) {
  const [actions, setActions] = useState<Action[]>([])
  const [loading, setLoading] = useState(true)
  const [error, setError] = useState<string | null>(null)

  useEffect(() => {
    const loadActions = async () => {
      try {
        setLoading(true)
        const params1: Record<string, string | number> = { status: "PROPOSED", limit: 100, project_id: projectId }
        const params2: Record<string, string | number> = { status: "APPROVED", limit: 100, project_id: projectId }

        const [proposedRes, approvedRes] = await Promise.all([
          fetchJSON<ActionsResponse>("/actions/prioritized", params1),
          fetchJSON<ActionsResponse>("/actions/prioritized", params2),
        ])

        if (proposedRes.error) throw new Error(proposedRes.error)
        if (approvedRes.error) throw new Error(approvedRes.error)

        const combined = [...(proposedRes.data?.items || []), ...(approvedRes.data?.items || [])]
        setActions(combined)
      } catch (err) {
        setError(err instanceof Error ? err.message : "Failed to load actions")
      } finally {
        setLoading(false)
      }
    }

    loadActions()
  }, [projectId])

  // Calculate metrics
  const totalImpressions = actions.reduce((sum, a) => sum + (a.gsc_metrics?.impressions || 0), 0)
  const totalClicks = actions.reduce((sum, a) => sum + (a.gsc_metrics?.clicks || 0), 0)
  const avgCTR = totalImpressions > 0 ? ((totalClicks / totalImpressions) * 100).toFixed(2) : "0.00"

  // Pages with highest opportunity (top 5 by impressions)
  // Group by URL (not page_id) for readable display
  const pageMap = new Map<string, { url: string; clicks: number; impressions: number; pageId: string }>()
  actions.forEach((a) => {
    const key = a.url || a.page_id // Use URL as key, fallback to page_id
    if (!pageMap.has(key)) {
      pageMap.set(key, { url: a.url, clicks: 0, impressions: 0, pageId: a.page_id })
    }
    const page = pageMap.get(key)!
    page.clicks += a.gsc_metrics?.clicks || 0
    page.impressions += a.gsc_metrics?.impressions || 0
  })

  const topPages = Array.from(pageMap, ([_, data]) => ({
    url: data.url || data.pageId.substring(0, 12) + '...', // Fallback to shortened page_id
    pageId: data.pageId,
    clicks: data.clicks,
    impressions: data.impressions,
    ctr: data.impressions > 0 ? ((data.clicks / data.impressions) * 100).toFixed(1) : "0",
  }))
    .sort((a, b) => b.impressions - a.impressions)
    .slice(0, 5)

  if (error) {
    return (
      <div className="p-8 bg-destructive/10 border border-destructive/20 rounded-lg">
        <p className="text-destructive font-medium">Error: {error}</p>
      </div>
    )
  }

  return (
    <div className="space-y-6">
      {/* KPI Cards */}
      <div className="grid grid-cols-1 md:grid-cols-3 gap-4">
        {loading ? (
          <>
            {[...Array(3)].map((_, i) => (
              <Card key={i}>
                <CardHeader>
                  <Skeleton className="h-4 w-24 mb-2" />
                  <Skeleton className="h-8 w-16" />
                </CardHeader>
              </Card>
            ))}
          </>
        ) : (
          <>
            <Card>
              <CardHeader className="flex flex-row items-center justify-between space-y-0 pb-2">
                <CardTitle className="text-sm font-medium">Search Visibility</CardTitle>
                <Eye className="h-4 w-4 text-primary" />
              </CardHeader>
              <CardContent>
                <div className="text-2xl font-bold">{totalImpressions.toLocaleString()}</div>
                <p className="text-xs text-muted-foreground">Total impressions</p>
              </CardContent>
            </Card>

            <Card>
              <CardHeader className="flex flex-row items-center justify-between space-y-0 pb-2">
                <CardTitle className="text-sm font-medium">Traffic Opportunity</CardTitle>
                <Mouse className="h-4 w-4 text-accent" />
              </CardHeader>
              <CardContent>
                <div className="text-2xl font-bold">{totalClicks.toLocaleString()}</div>
                <p className="text-xs text-muted-foreground">Total clicks</p>
              </CardContent>
            </Card>

            <Card>
              <CardHeader className="flex flex-row items-center justify-between space-y-0 pb-2">
                <CardTitle className="text-sm font-medium">Avg CTR</CardTitle>
                <TrendingUp className="h-4 w-4 text-primary" />
              </CardHeader>
              <CardContent>
                <div className="text-2xl font-bold">{avgCTR}%</div>
                <p className="text-xs text-muted-foreground">Click-through rate</p>
              </CardContent>
            </Card>
          </>
        )}
      </div>

      {/* Chart */}
      <Card>
        <CardHeader>
          <CardTitle>Top Pages Performance</CardTitle>
          <CardDescription>Clicks vs Impressions for pages with highest opportunity</CardDescription>
        </CardHeader>
        <CardContent>
          {loading ? (
            <Skeleton className="h-64 w-full" />
          ) : (
            <ResponsiveContainer width="100%" height={250}>
              <BarChart data={topPages}>
                <CartesianGrid strokeDasharray="3 3" />
                <XAxis 
                  dataKey="url" 
                  angle={-45} 
                  textAnchor="end" 
                  height={100} 
                  interval={0} 
                  tick={{ fontSize: 9 }}
                  tickFormatter={(value) => {
                    // Truncate long URLs for chart display
                    if (value.length > 30) return value.substring(0, 27) + '...'
                    return value
                  }}
                />
                <YAxis />
                <Tooltip />
                <Legend />
                <Bar dataKey="clicks" fill="#3b82f6" name="Clicks" />
                <Bar dataKey="impressions" fill="#8b5cf6" name="Impressions" />
              </BarChart>
            </ResponsiveContainer>
          )}
        </CardContent>
      </Card>

      {/* Pages List */}
      <Card>
        <CardHeader>
          <CardTitle>Pages with Highest Opportunity</CardTitle>
          <CardDescription>Pages with high impressions and room for CTR improvement</CardDescription>
        </CardHeader>
        <CardContent>
          {loading ? (
            <div className="space-y-2">
              {[...Array(5)].map((_, i) => (
                <Skeleton key={i} className="h-10 w-full" />
              ))}
            </div>
          ) : (
            <div className="overflow-x-auto">
              <table className="w-full text-sm">
                <thead>
                  <tr className="border-b border-border text-muted-foreground text-xs font-medium uppercase">
                    <th className="text-left py-3 px-2">URL</th>
                    <th className="text-center py-3 px-2">Impressions</th>
                    <th className="text-center py-3 px-2">Clicks</th>
                    <th className="text-center py-3 px-2">CTR</th>
                    <th className="text-left py-3 px-2">CTR Potential</th>
                  </tr>
                </thead>
                <tbody>
                  {topPages.map((page) => {
                    const potential =
                      page.impressions > 0 ? (
                        <Badge
                          variant={
                            Number(page.ctr) < 2 ? "destructive" : Number(page.ctr) < 5 ? "secondary" : "outline"
                          }
                        >
                          {Number(page.ctr) < 2 ? "High" : Number(page.ctr) < 5 ? "Medium" : "Low"}
                        </Badge>
                      ) : null

                    return (
                      <tr key={page.pageId} className="border-b border-border hover:bg-muted/50 transition-colors">
                        <td className="py-3 px-2 font-mono text-xs text-muted-foreground truncate max-w-sm" title={page.url}>
                          {page.url}
                        </td>
                        <td className="py-3 px-2 text-center font-semibold">{page.impressions.toLocaleString()}</td>
                        <td className="py-3 px-2 text-center">{page.clicks.toLocaleString()}</td>
                        <td className="py-3 px-2 text-center font-semibold">{page.ctr}%</td>
                        <td className="py-3 px-2">{potential}</td>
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
