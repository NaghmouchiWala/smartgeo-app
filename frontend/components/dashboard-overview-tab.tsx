"use client"

import { useState, useEffect } from "react"
import { Card, CardContent, CardDescription, CardHeader, CardTitle } from "@/components/ui/card"
import { Badge } from "@/components/ui/badge"
import { fetchJSON } from "@/lib/api-client"
import { BarChart, Bar, LineChart, Line, XAxis, YAxis, CartesianGrid, Tooltip, Legend, ResponsiveContainer, Cell } from "recharts"
import { TrendingUp, Target, Award, FileCheck } from "lucide-react"
import { Skeleton } from "@/components/ui/skeleton"
import { Button } from "@/components/ui/button"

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

export function DashboardOverviewTab({ projectId, onActionClick }: { projectId: string; onActionClick?: (action: Action) => void }) {
  const [proposedActions, setProposedActions] = useState<Action[]>([])
  const [approvedActions, setApprovedActions] = useState<Action[]>([])
  const [loading, setLoading] = useState(true)
  const [error, setError] = useState<string | null>(null)

  useEffect(() => {
    const loadActions = async () => {
      try {
        setLoading(true)
        const params: Record<string, string | number> = { status: "PROPOSED", limit: 100, project_id: projectId }
        const params2: Record<string, string | number> = { status: "APPROVED", limit: 100, project_id: projectId }

        const [proposedRes, approvedRes] = await Promise.all([
          fetchJSON<ActionsResponse>("/actions/prioritized", params),
          fetchJSON<ActionsResponse>("/actions/prioritized", params2),
        ])

        if (proposedRes.error) throw new Error(proposedRes.error)
        if (approvedRes.error) throw new Error(approvedRes.error)

        setProposedActions(proposedRes.data?.items || [])
        setApprovedActions(approvedRes.data?.items || [])
      } catch (err) {
        setError(err instanceof Error ? err.message : "Failed to load actions")
      } finally {
        setLoading(false)
      }
    }

    loadActions()
  }, [projectId])

  const allActions = [...proposedActions, ...approvedActions].map(a => ({
    ...a,
    priority_score: Number(a.priority_score) || 0,
  }))
  const avgPriority = allActions.length > 0 ? Math.round(allActions.reduce((sum, a) => sum + a.priority_score, 0) / allActions.length) : 0
  const pagesCovered = new Set(allActions.map((a) => a.page_id)).size

  // Priority score distribution
  const priorityDistribution = [
    { range: "0-10", count: allActions.filter((a) => a.priority_score < 10).length },
    { range: "10-20", count: allActions.filter((a) => a.priority_score >= 10 && a.priority_score < 20).length },
    { range: "20-40", count: allActions.filter((a) => a.priority_score >= 20 && a.priority_score < 40).length },
    { range: "40-60", count: allActions.filter((a) => a.priority_score >= 40 && a.priority_score < 60).length },
    { range: "60-80", count: allActions.filter((a) => a.priority_score >= 60 && a.priority_score < 80).length },
    { range: "80-100", count: allActions.filter((a) => a.priority_score >= 80).length },
  ]

  // Actions by type
  const typeMap = new Map<string, number>()
  allActions.forEach((a) => {
    typeMap.set(a.type, (typeMap.get(a.type) || 0) + 1)
  })
  const actionsByType = Array.from(typeMap, ([name, count]) => ({ name, count })).slice(0, 5)

  // Calculate max counts and generate integer ticks (with breathing room)
  const maxPriorityCount = Math.max(2, ...priorityDistribution.map(d => d.count), 1) + 1
  const maxTypeCount = Math.max(2, ...actionsByType.map(d => d.count), 1) + 1

  const makeIntTicks = (max: number) => {
    return Array.from({ length: max + 1 }, (_, i) => i) // 0..max
  }

  const priorityTicks = makeIntTicks(maxPriorityCount)
  const typeTicks = makeIntTicks(maxTypeCount)

  // Top actions
  const topActions = proposedActions.sort((a, b) => b.priority_score - a.priority_score).slice(0, 10)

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
      <div className="grid grid-cols-1 md:grid-cols-2 lg:grid-cols-4 gap-4">
        {loading ? (
          <>
            {[...Array(4)].map((_, i) => (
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
                <CardTitle className="text-sm font-medium">Proposed Actions</CardTitle>
                <Target className="h-4 w-4 text-primary" />
              </CardHeader>
              <CardContent>
                <div className="text-2xl font-bold">{proposedActions.length}</div>
                <p className="text-xs text-muted-foreground">Awaiting review</p>
              </CardContent>
            </Card>

            <Card>
              <CardHeader className="flex flex-row items-center justify-between space-y-0 pb-2">
                <CardTitle className="text-sm font-medium">Approved Actions</CardTitle>
                <Award className="h-4 w-4 text-accent" />
              </CardHeader>
              <CardContent>
                <div className="text-2xl font-bold">{approvedActions.length}</div>
                <p className="text-xs text-muted-foreground">Ready to apply</p>
              </CardContent>
            </Card>

            <Card>
              <CardHeader className="flex flex-row items-center justify-between space-y-0 pb-2">
                <CardTitle className="text-sm font-medium">Avg Priority</CardTitle>
                <TrendingUp className="h-4 w-4 text-primary" />
              </CardHeader>
              <CardContent>
                <div className="text-2xl font-bold">{avgPriority}</div>
                <p className="text-xs text-muted-foreground">Score 0-100</p>
              </CardContent>
            </Card>

            <Card>
              <CardHeader className="flex flex-row items-center justify-between space-y-0 pb-2">
                <CardTitle className="text-sm font-medium">Pages Covered</CardTitle>
                <FileCheck className="h-4 w-4 text-primary" />
              </CardHeader>
              <CardContent>
                <div className="text-2xl font-bold">{pagesCovered}</div>
                <p className="text-xs text-muted-foreground">Unique URLs</p>
              </CardContent>
            </Card>
          </>
        )}
      </div>

      {/* Charts */}
      <div className="grid grid-cols-1 lg:grid-cols-2 gap-6">
        <Card>
          <CardHeader>
            <CardTitle>Priority Score Distribution</CardTitle>
            <CardDescription>Actions grouped by priority range</CardDescription>
          </CardHeader>
          <CardContent>
            {loading ? (
              <Skeleton className="h-64 w-full" />
            ) : (
              <ResponsiveContainer width="100%" height={250}>
                <BarChart data={priorityDistribution}>
                  <CartesianGrid strokeDasharray="3 3" />
                  <XAxis dataKey="range" />
                  <YAxis
                    allowDecimals={false}
                    domain={[0, Math.max(1, maxPriorityCount)]}
                    ticks={priorityTicks}
                  />
                  <Tooltip />
                  <Bar dataKey="count" fill="#3b82f6" />
                </BarChart>
              </ResponsiveContainer>
            )}
          </CardContent>
        </Card>

        <Card>
          <CardHeader>
            <CardTitle>Actions by Type</CardTitle>
            <CardDescription>Top 5 action types</CardDescription>
          </CardHeader>
          <CardContent>
            {loading ? (
              <Skeleton className="h-64 w-full" />
            ) : (
              <ResponsiveContainer width="100%" height={250}>
                <BarChart data={actionsByType}>
                  <CartesianGrid strokeDasharray="3 3" />
                  <XAxis dataKey="name" angle={-45} textAnchor="end" height={80} interval={0} tick={{ fontSize: 12 }} />
                  <YAxis
                    allowDecimals={false}
                    domain={[0, Math.max(1, maxTypeCount)]}
                    ticks={typeTicks}
                  />
                  <Tooltip />
                  <Bar dataKey="count" fill="#8b5cf6" />
                </BarChart>
              </ResponsiveContainer>
            )}
          </CardContent>
        </Card>
      </div>

      {/* Top Actions Table */}
      <Card>
        <CardHeader>
          <CardTitle>Top Prioritized Actions</CardTitle>
          <CardDescription>Highest priority proposed actions</CardDescription>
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
                    <th className="text-left py-3 px-2">Type</th>
                    <th className="text-left py-3 px-2">URL</th>
                    <th className="text-center py-3 px-2">Priority</th>
                    <th className="text-center py-3 px-2">Clicks</th>
                    <th className="text-center py-3 px-2">Impressions</th>
                    <th className="text-left py-3 px-2">Status</th>
                    <th className="text-left py-3 px-2">Updated</th>
                  </tr>
                </thead>
                <tbody>
                  {topActions.map((action) => (
                    <tr
                      key={action.id}
                      onClick={() => onActionClick?.(action)}
                      className="border-b border-border hover:bg-muted/50 cursor-pointer transition-colors"
                    >
                      <td className="py-3 px-2">
                        <Badge variant="outline" className="text-xs">
                          {action.type}
                        </Badge>
                      </td>
                      <td className="py-3 px-2 font-mono text-xs text-muted-foreground truncate max-w-xs">
                        {action.url}
                      </td>
                      <td className="py-3 px-2 text-center font-semibold">{action.priority_score}</td>
                      <td className="py-3 px-2 text-center">{action.gsc_metrics?.clicks || "—"}</td>
                      <td className="py-3 px-2 text-center">{action.gsc_metrics?.impressions || "—"}</td>
                      <td className="py-3 px-2">
                        <Badge variant={action.status === "PROPOSED" ? "secondary" : "default"}>{action.status}</Badge>
                      </td>
                      <td className="py-3 px-2 text-xs text-muted-foreground">{new Date(action.updated_at).toLocaleDateString()}</td>
                    </tr>
                  ))}
                </tbody>
              </table>
            </div>
          )}
        </CardContent>
      </Card>
    </div>
  )
}
