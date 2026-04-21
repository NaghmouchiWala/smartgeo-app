"use client"

import { useEffect, useMemo, useState } from "react"
import { Card, CardContent, CardDescription, CardHeader, CardTitle } from "@/components/ui/card"
import { Badge } from "@/components/ui/badge"
import { Progress } from "@/components/ui/progress"
import { fetchJSON } from "@/lib/api-client"
import { formatIssueLabel } from "@/lib/constants"
import { Skeleton } from "@/components/ui/skeleton"
import type { AuditSummary } from "@/lib/audit-types"
import type { PrioritizedActionsResponse } from "@/lib/action-types"
import {
  AlertTriangle,
  AlertCircle,
  Info,
  ShieldCheck,
  CheckCircle2,
} from "lucide-react"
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

type SeverityLevel = "FATAL" | "HIGH" | "MEDIUM" | "LOW"

const SEVERITY_MAP: Record<string, SeverityLevel> = {
  UPDATE_TITLE: "HIGH",
  ADD_H1: "MEDIUM",
  SET_CANONICAL: "MEDIUM",
  META_DESCRIPTION: "MEDIUM",
  UPDATE_META_DESCRIPTION: "MEDIUM",
  SET_HTML_LANG: "LOW",
  SET_VIEWPORT: "HIGH",
  ADD_ALT_TEXT: "LOW",
}

function getSeverity(type: string): SeverityLevel {
  return SEVERITY_MAP[type] || "LOW"
}

const SEVERITY_COLORS = {
  FATAL: {
    bg: "bg-rose-600/10",
    text: "text-rose-800",
    border: "border-rose-300",
    fill: "#be123c",
  },
  HIGH: {
    bg: "bg-red-500/10",
    text: "text-red-700",
    border: "border-red-200",
    fill: "hsl(var(--destructive))",
  },
  MEDIUM: {
    bg: "bg-amber-500/10",
    text: "text-amber-700",
    border: "border-amber-200",
    fill: "var(--chart-4)",
  },
  LOW: {
    bg: "bg-blue-500/10",
    text: "text-blue-700",
    border: "border-blue-200",
    fill: "var(--chart-1)",
  },
} as const

const SEVERITY_ORDER: Record<SeverityLevel, number> = {
  FATAL: 0,
  HIGH: 1,
  MEDIUM: 2,
  LOW: 3,
}

function normalizeSeverity(raw: string): SeverityLevel {
  const severity = raw.toUpperCase()
  if (severity === "FATAL") return "FATAL"
  if (severity === "CRITICAL" || severity === "HIGH") return "HIGH"
  if (severity === "MEDIUM") return "MEDIUM"
  return "LOW"
}

function severityLabel(severity: SeverityLevel): string {
  if (severity === "FATAL") return "Blocked"
  if (severity === "HIGH") return "Urgent"
  if (severity === "MEDIUM") return "Important"
  return "Minor"
}

export function DashboardAuditTab({ projectId }: { projectId: string }) {
  const [actions, setActions] = useState<Action[]>([])
  const [auditSummary, setAuditSummary] = useState<AuditSummary | null>(null)
  const [loading, setLoading] = useState(true)
  const [error, setError] = useState<string | null>(null)

  useEffect(() => {
    const loadData = async () => {
      try {
        setLoading(true)
        setError(null)

        const auditRes = await fetchJSON<AuditSummary>(
          `/projects/${projectId}/audit/summary`,
        )

        if (!auditRes.error && auditRes.data) {
          setAuditSummary(auditRes.data)
          if (auditRes.data.issue_details?.length) {
            setActions([])
          } else {
            const actionsRes = await fetchJSON<PrioritizedActionsResponse>(
              `/projects/${projectId}/actions/prioritized`,
              {
                status: "PROPOSED",
                limit: 50,
                offset: 0,
                scan_scope: "latest_completed",
              },
            )
            if (actionsRes.error) {
              throw new Error(actionsRes.error)
            }
            setActions(actionsRes.data?.items || [])
          }
        } else if (auditRes.error) {
          throw new Error(auditRes.error)
        }
      } catch (err) {
        setError(err instanceof Error ? err.message : "Failed to load audit data")
      } finally {
        setLoading(false)
      }
    }

    void loadData()
  }, [projectId])

  const issues = useMemo(() => {
    // Prefer backend issue_details when available (real audit engine severity)
    if (auditSummary?.issue_details?.length) {
      return auditSummary.issue_details.map((detail) => {
        return {
          type: detail.id,
          label: formatIssueLabel(detail.id),
          severity: normalizeSeverity(detail.severity),
          affectedUrls: detail.affected_pages,
          avgScore: 0,
          count: detail.affected_pages,
        }
      }).sort((a, b) => {
        return SEVERITY_ORDER[a.severity] - SEVERITY_ORDER[b.severity] || b.count - a.count
      })
    }

    // Fallback to action-based grouping
    const issueMap = new Map<
      string,
      {
        urls: Set<string>
        avgScore: number
        count: number
        severity: SeverityLevel
      }
    >()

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

      const issue = issueMap.get(key)
      if (!issue) return
      issue.urls.add(action.page_id)
      issue.avgScore += action.priority_score
      issue.count += 1
    })

    return Array.from(issueMap, ([type, data]) => ({
      type,
      label: formatIssueLabel(type),
      severity: data.severity,
      affectedUrls: data.urls.size,
      avgScore: Math.round(data.avgScore / data.count),
      count: data.count,
    })).sort((a, b) => {
      return SEVERITY_ORDER[a.severity] - SEVERITY_ORDER[b.severity] || b.avgScore - a.avgScore
    })
  }, [actions, auditSummary])

  // Use backend counts when available — sum critical+high into one bucket
  const _sevCount = (sev: string) =>
    auditSummary?.issues_by_severity.find((s) => s.severity === sev)?.count ?? 0
  const fatalSeverity = auditSummary ? _sevCount("fatal") : issues.filter((i) => i.severity === "FATAL").length
  const highSeverity = auditSummary
    ? _sevCount("critical") + _sevCount("high")
    : actions.filter((a) => getSeverity(a.type) === "HIGH").length
  const mediumSeverity = auditSummary
    ? _sevCount("medium")
    : actions.filter((a) => getSeverity(a.type) === "MEDIUM").length
  const lowSeverity = auditSummary
    ? _sevCount("low")
    : actions.filter((a) => getSeverity(a.type) === "LOW").length
  const indexabilitySummary = auditSummary?.indexability_summary
  const blockedPages = indexabilitySummary?.blocked ?? fatalSeverity
  const atRiskPages = indexabilitySummary?.at_risk ?? 0
  const indexablePages = indexabilitySummary?.indexable ?? 0
  const surfacedRecommendations = auditSummary?.action_surfaced_total ?? actions.length
  const candidateRecommendations =
    auditSummary?.action_candidates_total ?? surfacedRecommendations + (auditSummary?.action_suppressed_total ?? 0)
  const suppressedRecommendations =
    auditSummary?.action_suppressed_total ?? Math.max(0, candidateRecommendations - surfacedRecommendations)

  // Use real audit score from backend (average of per-page audit scores)
  const auditScore = auditSummary?.audit_score ?? 0

  const chartData = issues.map((issue) => ({
    label: issue.label.length > 25 ? `${issue.label.substring(0, 22)}...` : issue.label,
    count: issue.count,
    severity: issue.severity,
  }))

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
      <div className="grid grid-cols-1 gap-4 sm:grid-cols-2 xl:grid-cols-6">
        {loading ? (
          [...Array(6)].map((_, i) => (
            <Card key={i}>
              <CardHeader>
                <Skeleton className="mb-2 h-4 w-24" />
                <Skeleton className="h-8 w-16" />
              </CardHeader>
            </Card>
          ))
        ) : (
          <>
            <Card className="sm:col-span-2 xl:col-span-1">
              <CardHeader className="flex flex-row items-center justify-between space-y-0 pb-2">
                <CardTitle className="text-sm font-medium">Site Health</CardTitle>
                <ShieldCheck className="h-4 w-4 text-green-600" />
              </CardHeader>
              <CardContent>
                <div
                  className={`text-3xl font-bold font-data ${
                    auditScore >= 70
                      ? "text-green-600"
                      : auditScore >= 40
                        ? "text-amber-600"
                        : "text-red-600"
                  }`}
                >
                  {auditScore}
                </div>
                <Progress value={auditScore} className="mt-2 h-1.5" />
              </CardContent>
            </Card>

            <Card>
              <CardHeader className="flex flex-row items-center justify-between space-y-0 pb-2">
                <div className="flex items-center gap-2">
                  <CardTitle className="text-sm font-medium">Recommendations</CardTitle>
                  <Badge variant="outline" className="text-[10px] uppercase tracking-wide">
                    Surfaced vs suppressed
                  </Badge>
                </div>
                <AlertCircle className="h-4 w-4 text-muted-foreground" />
              </CardHeader>
              <CardContent>
                <div className="text-3xl font-bold font-data">{surfacedRecommendations}</div>
                <p className="mt-1 text-xs text-muted-foreground">Surfaced for review in the latest audit</p>
                <div className="mt-3 grid grid-cols-2 gap-2">
                  <div className="rounded-md border border-border bg-muted/20 p-2">
                    <p className="text-[10px] font-medium uppercase tracking-wide text-muted-foreground">Suppressed</p>
                    <p className="mt-1 text-lg font-bold font-data">{suppressedRecommendations}</p>
                  </div>
                  <div className="rounded-md border border-border bg-muted/20 p-2">
                    <p className="text-[10px] font-medium uppercase tracking-wide text-muted-foreground">Detected</p>
                    <p className="mt-1 text-lg font-bold font-data">{candidateRecommendations}</p>
                  </div>
                </div>
              </CardContent>
            </Card>

            <Card>
              <CardHeader className="flex flex-row items-center justify-between space-y-0 pb-2">
                <CardTitle className="text-sm font-medium">Blocked Pages</CardTitle>
                <AlertCircle className="h-4 w-4 text-rose-600" />
              </CardHeader>
              <CardContent>
                <div className="text-3xl font-bold font-data text-rose-700">{blockedPages}</div>
                <p className="mt-1 text-xs text-muted-foreground">Pages with fatal indexability issues</p>
              </CardContent>
            </Card>

            <Card>
              <CardHeader className="flex flex-row items-center justify-between space-y-0 pb-2">
                <CardTitle className="text-sm font-medium">Urgent</CardTitle>
                <AlertTriangle className="h-4 w-4 text-red-500" />
              </CardHeader>
              <CardContent>
                <div className="text-3xl font-bold font-data text-red-600">{highSeverity}</div>
                <p className="mt-1 text-xs text-muted-foreground">High impact fixes</p>
              </CardContent>
            </Card>

            <Card>
              <CardHeader className="flex flex-row items-center justify-between space-y-0 pb-2">
                <CardTitle className="text-sm font-medium">Important</CardTitle>
                <AlertTriangle className="h-4 w-4 text-amber-500" />
              </CardHeader>
              <CardContent>
                <div className="text-3xl font-bold font-data text-amber-600">{mediumSeverity}</div>
                <p className="mt-1 text-xs text-muted-foreground">Medium impact fixes</p>
              </CardContent>
            </Card>

            <Card>
              <CardHeader className="flex flex-row items-center justify-between space-y-0 pb-2">
                <CardTitle className="text-sm font-medium">Minor</CardTitle>
                <Info className="h-4 w-4 text-blue-500" />
              </CardHeader>
              <CardContent>
                <div className="text-3xl font-bold font-data text-blue-600">{lowSeverity}</div>
                <p className="mt-1 text-xs text-muted-foreground">Low impact fixes</p>
              </CardContent>
            </Card>
          </>
        )}
      </div>

      {!loading && indexabilitySummary ? (
        <Card>
          <CardHeader className="pb-3">
            <CardTitle className="text-base">Indexability Status</CardTitle>
            <CardDescription>How many pages are blocked, at risk, or indexable in the latest audits</CardDescription>
          </CardHeader>
          <CardContent className="grid grid-cols-1 gap-3 sm:grid-cols-3">
            <div className="rounded-lg border border-rose-300 bg-rose-600/10 p-4">
              <p className="text-xs font-medium uppercase tracking-wide text-rose-800">Blocked</p>
              <p className="mt-2 text-3xl font-bold font-data text-rose-800">{blockedPages}</p>
            </div>
            <div className="rounded-lg border border-amber-200 bg-amber-500/10 p-4">
              <p className="text-xs font-medium uppercase tracking-wide text-amber-800">At Risk</p>
              <p className="mt-2 text-3xl font-bold font-data text-amber-700">{atRiskPages}</p>
            </div>
            <div className="rounded-lg border border-green-200 bg-green-500/10 p-4">
              <p className="text-xs font-medium uppercase tracking-wide text-green-800">Indexable</p>
              <p className="mt-2 text-3xl font-bold font-data text-green-700">{indexablePages}</p>
            </div>
          </CardContent>
        </Card>
      ) : null}

      <div className="grid grid-cols-1 gap-6 lg:grid-cols-2">
        <Card>
          <CardHeader>
            <CardTitle className="text-base">Opportunity Categories</CardTitle>
            <CardDescription>Where improvements are concentrated</CardDescription>
          </CardHeader>
          <CardContent>
            {loading ? (
              <Skeleton className="h-64 w-full" />
            ) : (
              <ResponsiveContainer width="100%" height={280}>
                <BarChart data={chartData} layout="vertical" margin={{ left: 10, right: 24 }}>
                  <CartesianGrid strokeDasharray="3 3" className="stroke-border" />
                  <XAxis type="number" allowDecimals={false} tick={{ fontSize: 12 }} />
                  <YAxis type="category" dataKey="label" width={160} tick={{ fontSize: 11 }} />
                  <Tooltip
                    contentStyle={{
                      backgroundColor: "var(--background)",
                      borderColor: "var(--border)",
                      borderRadius: "8px",
                      fontSize: "12px",
                    }}
                  />
                  <Bar dataKey="count" radius={[0, 6, 6, 0]}>
                    {chartData.map((entry, i) => (
                      <Cell key={i} fill={SEVERITY_COLORS[entry.severity].fill} />
                    ))}
                    <LabelList dataKey="count" position="right" className="fill-muted-foreground text-xs" />
                  </Bar>
                </BarChart>
              </ResponsiveContainer>
            )}
          </CardContent>
        </Card>

        <Card>
          <CardHeader>
            <CardTitle className="text-base">Priority Recommendations</CardTitle>
            <CardDescription>Grouped by impact and fix type</CardDescription>
          </CardHeader>
          <CardContent>
            {loading ? (
              <div className="space-y-2">
                {[...Array(5)].map((_, i) => (
                  <Skeleton key={i} className="h-12 w-full" />
                ))}
              </div>
            ) : issues.length === 0 ? (
              <div className="py-12 text-center">
                <CheckCircle2 className="mx-auto mb-3 h-10 w-10 text-green-500" />
                <p className="text-sm text-muted-foreground">No critical items found. Your site looks solid.</p>
              </div>
            ) : (
              <div className="space-y-3">
                {issues.map((issue) => {
                  const colors = SEVERITY_COLORS[issue.severity]
                  return (
                    <div
                      key={issue.type}
                      className={`flex items-center justify-between rounded-lg border p-3 ${colors.border} ${colors.bg}`}
                    >
                      <div className="min-w-0 flex-1">
                        <div className="mb-1 flex items-center gap-2">
                          <Badge
                            variant={
                              issue.severity === "FATAL" || issue.severity === "HIGH"
                                ? "destructive"
                                : issue.severity === "MEDIUM"
                                  ? "secondary"
                                  : "outline"
                            }
                            className="shrink-0 text-[10px]"
                          >
                            {severityLabel(issue.severity)}
                          </Badge>
                          <span className="truncate text-sm font-medium">{issue.label}</span>
                        </div>
                        <p className="text-xs text-muted-foreground">
                          {issue.affectedUrls} page{issue.affectedUrls !== 1 ? "s" : ""} affected
                        </p>
                      </div>
                      <div className="ml-4 shrink-0 text-right">
                        <p className="text-lg font-bold font-data">{issue.count}</p>
                        <p className="text-[10px] text-muted-foreground">items</p>
                      </div>
                    </div>
                  )
                })}
              </div>
            )}
          </CardContent>
        </Card>
      </div>
    </div>
  )
}
