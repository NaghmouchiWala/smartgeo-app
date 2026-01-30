"use client"

import { useState, useEffect } from "react"
import { Card, CardContent, CardDescription, CardHeader, CardTitle } from "@/components/ui/card"
import { Badge } from "@/components/ui/badge"
import { fetchJSON } from "@/lib/api-client"
import { Skeleton } from "@/components/ui/skeleton"
import { AlertTriangle, AlertCircle, Info } from "lucide-react"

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

const SEVERITY_MAP: Record<string, "HIGH" | "MEDIUM" | "LOW"> = {
  UPDATE_TITLE: "HIGH",
  ADD_H1: "HIGH",
  SET_CANONICAL: "HIGH",
  META_DESCRIPTION: "MEDIUM",
  SET_HTML_LANG: "MEDIUM",
}

function getSeverity(type: string): "HIGH" | "MEDIUM" | "LOW" {
  return SEVERITY_MAP[type] || "LOW"
}

export function DashboardAuditTab({ projectId }: { projectId: string }) {
  const [actions, setActions] = useState<Action[]>([])
  const [loading, setLoading] = useState(true)
  const [error, setError] = useState<string | null>(null)

  useEffect(() => {
    const loadActions = async () => {
      try {
        setLoading(true)
        const params: Record<string, string | number> = {
          status: "PROPOSED",
          limit: 100,
          offset: 0,
          project_id: projectId,
        }

        const res = await fetchJSON<ActionsResponse>("/actions/prioritized", params)

        if (res.error) throw new Error(res.error)
        setActions(res.data?.items || [])
      } catch (err) {
        setError(err instanceof Error ? err.message : "Failed to load actions")
      } finally {
        setLoading(false)
      }
    }

    loadActions()
  }, [projectId])

  // Group by type and calculate severity
  const issueMap = new Map<string, { urls: Set<string>; avgScore: number; count: number; severity: "HIGH" | "MEDIUM" | "LOW" }>()

  actions.forEach((action) => {
    const key = action.type
    const severity = getSeverity(key)

    if (!issueMap.has(key)) {
      issueMap.set(key, {
        urls: new Set(),
        avgScore: 0,
        count: 0,
        severity,
      })
    }

    const issue = issueMap.get(key)!
    issue.urls.add(action.page_id)
    issue.avgScore += action.priority_score
    issue.count += 1
  })

  // Recalculate averages
  const issues = Array.from(issueMap, ([type, data]) => ({
    type,
    severity: data.severity,
    affectedUrls: data.urls.size,
    avgScore: Math.round(data.avgScore / data.count),
    count: data.count,
  })).sort((a, b) => b.avgScore - a.avgScore)

  const totalIssues = actions.length
  const highSeverity = actions.filter((a) => getSeverity(a.type) === "HIGH").length
  const mediumSeverity = actions.filter((a) => getSeverity(a.type) === "MEDIUM").length
  const lowSeverity = actions.filter((a) => getSeverity(a.type) === "LOW").length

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
                <CardTitle className="text-sm font-medium">Total Issues</CardTitle>
                <AlertCircle className="h-4 w-4 text-muted-foreground" />
              </CardHeader>
              <CardContent>
                <div className="text-2xl font-bold">{totalIssues}</div>
                <p className="text-xs text-muted-foreground">All proposed actions</p>
              </CardContent>
            </Card>

            <Card>
              <CardHeader className="flex flex-row items-center justify-between space-y-0 pb-2">
                <CardTitle className="text-sm font-medium">High Severity</CardTitle>
                <AlertTriangle className="h-4 w-4 text-red-500" />
              </CardHeader>
              <CardContent>
                <div className="text-2xl font-bold">{highSeverity}</div>
                <p className="text-xs text-muted-foreground">Critical issues</p>
              </CardContent>
            </Card>

            <Card>
              <CardHeader className="flex flex-row items-center justify-between space-y-0 pb-2">
                <CardTitle className="text-sm font-medium">Medium Severity</CardTitle>
                <AlertTriangle className="h-4 w-4 text-yellow-500" />
              </CardHeader>
              <CardContent>
                <div className="text-2xl font-bold">{mediumSeverity}</div>
                <p className="text-xs text-muted-foreground">Important issues</p>
              </CardContent>
            </Card>

            <Card>
              <CardHeader className="flex flex-row items-center justify-between space-y-0 pb-2">
                <CardTitle className="text-sm font-medium">Low Severity</CardTitle>
                <Info className="h-4 w-4 text-blue-500" />
              </CardHeader>
              <CardContent>
                <div className="text-2xl font-bold">{lowSeverity}</div>
                <p className="text-xs text-muted-foreground">Minor issues</p>
              </CardContent>
            </Card>
          </>
        )}
      </div>

      {/* Top Issues Table */}
      <Card>
        <CardHeader>
          <CardTitle>Top Issues</CardTitle>
          <CardDescription>Issues grouped by type and severity</CardDescription>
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
                    <th className="text-left py-3 px-2">Issue Type</th>
                    <th className="text-left py-3 px-2">Severity</th>
                    <th className="text-center py-3 px-2">Affected URLs</th>
                    <th className="text-center py-3 px-2">Avg Priority</th>
                    <th className="text-center py-3 px-2">Count</th>
                  </tr>
                </thead>
                <tbody>
                  {issues.map((issue) => (
                    <tr key={issue.type} className="border-b border-border hover:bg-muted/50 transition-colors">
                      <td className="py-3 px-2">
                        <Badge variant="outline" className="text-xs">
                          {issue.type}
                        </Badge>
                      </td>
                      <td className="py-3 px-2">
                        <Badge
                          variant={
                            issue.severity === "HIGH"
                              ? "destructive"
                              : issue.severity === "MEDIUM"
                                ? "secondary"
                                : "outline"
                          }
                          className="text-xs"
                        >
                          {issue.severity}
                        </Badge>
                      </td>
                      <td className="py-3 px-2 text-center font-semibold">{issue.affectedUrls}</td>
                      <td className="py-3 px-2 text-center">{issue.avgScore}</td>
                      <td className="py-3 px-2 text-center">{issue.count}</td>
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
