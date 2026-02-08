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
  ResponsiveContainer,
  Cell,
  LabelList,
} from "recharts"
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

const ACTION_TYPE_LABELS: Record<string, string> = {
  UPDATE_TITLE: "Update title",
  UPDATE_META_DESCRIPTION: "Update meta description",
  SET_CANONICAL: "Set canonical",
  ADD_H1: "Add H1",
  ADD_ALT_TEXT: "Add alt text",
}

function formatActionType(type: string): string {
  if (ACTION_TYPE_LABELS[type]) {
    return ACTION_TYPE_LABELS[type]
  }
  return type.replaceAll("_", " ").toLowerCase().replace(/^\w/, (m) => m.toUpperCase())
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
  const [loading, setLoading] = useState(true)
  const [error, setError] = useState<string | null>(null)
  const [selectedTypeFilter, setSelectedTypeFilter] = useState<string | null>(null)

  useEffect(() => {
    const loadActions = async () => {
      try {
        setLoading(true)
        const proposedParams: Record<string, string | number> = {
          status: "PROPOSED",
          limit: 100,
          project_id: projectId,
        }
        const approvedParams: Record<string, string | number> = {
          status: "APPROVED",
          limit: 100,
          project_id: projectId,
        }

        const [proposedRes, approvedRes] = await Promise.all([
          fetchJSON<ActionsResponse>("/actions/prioritized", proposedParams),
          fetchJSON<ActionsResponse>("/actions/prioritized", approvedParams),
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

    void loadActions()
  }, [projectId, refreshTrigger])

  const allActions = useMemo(
    () =>
      [...proposedActions, ...approvedActions].map((action) => ({
        ...action,
        priority_score: Number(action.priority_score) || 0,
      })),
    [approvedActions, proposedActions],
  )

  const avgPriority =
    allActions.length > 0
      ? Math.round(allActions.reduce((sum, action) => sum + action.priority_score, 0) / allActions.length)
      : 0

  const pagesCovered = new Set(allActions.map((action) => action.page_id)).size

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
        <p className="font-medium text-destructive">Error: {error}</p>
      </div>
    )
  }

  const isTypeActive = (type: string) => selectedTypeFilter === type
  const toggleTypeFilter = (type: string) => {
    setSelectedTypeFilter((current) => (current === type ? null : type))
  }

  return (
    <div className="space-y-6">
      <div className="grid grid-cols-1 gap-4 md:grid-cols-2 lg:grid-cols-4">
        {loading ? (
          <>
            {[...Array(4)].map((_, i) => (
              <Card key={i}>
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

      {!loading ? (
        <Card className="border-primary/20 bg-primary/5">
          <CardContent className="pt-4">
            <div className="flex flex-col gap-3 sm:flex-row sm:items-center sm:justify-between">
              <div className="grid gap-1 text-sm">
                <p className="font-medium">{concentrationRate}% of actions are in medium priority (20-60)</p>
                <p className="text-muted-foreground">
                  Dominant action type: <span className="font-medium text-foreground">{topTypeLabel}</span>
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
                  <YAxis allowDecimals={false} domain={[0, Math.max(1, maxPriorityCount)]} ticks={priorityTicks} />
                  <Tooltip />
                  <Bar dataKey="count" fill="var(--chart-1)" radius={[6, 6, 0, 0]}>
                    <LabelList dataKey="count" position="top" className="fill-muted-foreground text-xs" />
                  </Bar>
                </BarChart>
              </ResponsiveContainer>
            )}
          </CardContent>
        </Card>

        <Card>
          <CardHeader>
            <CardTitle>Actions by Type</CardTitle>
            <CardDescription>Click a bar to filter top actions</CardDescription>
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
                  <Tooltip formatter={(value: number) => [`${value}`, "Actions"]} labelFormatter={(value) => `${value}`} />
                  <Bar
                    dataKey="count"
                    fill="var(--chart-2)"
                    radius={[0, 6, 6, 0]}
                    cursor="pointer"
                    onClick={(entry) => {
                      if (entry?.type) {
                        toggleTypeFilter(entry.type)
                      }
                    }}
                  >
                    {actionsByType.map((entry) => (
                      <Cell
                        key={`type-cell-${entry.type}`}
                        fill={isTypeActive(entry.type) ? "var(--chart-2)" : "var(--chart-3)"}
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
          <CardTitle>Top Prioritized Actions</CardTitle>
          <CardDescription>
            {selectedTypeFilter
              ? `Filtered by ${formatActionType(selectedTypeFilter)}`
              : "Highest priority proposed actions"}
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
              No top actions match the selected type filter.
            </div>
          ) : (
            <div className="overflow-x-auto">
              <table className="w-full text-sm">
                <thead>
                  <tr className="border-b border-border text-xs font-medium uppercase text-muted-foreground">
                    <th className="px-2 py-3 text-left">Type</th>
                    <th className="px-2 py-3 text-left">URL</th>
                    <th className="px-2 py-3 text-center">Priority</th>
                    <th className="px-2 py-3 text-center">Clicks</th>
                    <th className="px-2 py-3 text-center">Impressions</th>
                    <th className="px-2 py-3 text-left">Status</th>
                    <th className="px-2 py-3 text-left">Updated</th>
                  </tr>
                </thead>
                <tbody>
                  {displayedTopActions.map((action) => (
                    <tr
                      key={action.id}
                      onClick={() => onActionClick?.(action)}
                      className="cursor-pointer border-b border-border transition-colors hover:bg-muted/50"
                    >
                      <td className="px-2 py-3">
                        <Badge variant={isTypeActive(action.type) ? "default" : "outline"} className="text-xs">
                          {formatActionType(action.type)}
                        </Badge>
                      </td>
                      <td className="max-w-xs truncate px-2 py-3 font-mono text-xs text-muted-foreground">{action.url}</td>
                      <td className="px-2 py-3 text-center font-semibold">{action.priority_score}</td>
                      <td className="px-2 py-3 text-center">{action.gsc_metrics?.clicks ?? "-"}</td>
                      <td className="px-2 py-3 text-center">{action.gsc_metrics?.impressions ?? "-"}</td>
                      <td className="px-2 py-3">
                        <Badge variant={action.status === "PROPOSED" ? "secondary" : "default"}>{action.status}</Badge>
                      </td>
                      <td className="px-2 py-3 text-xs text-muted-foreground">{new Date(action.updated_at).toLocaleDateString()}</td>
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
