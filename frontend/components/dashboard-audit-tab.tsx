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

interface OverviewStats {
  seo_health_score: number
}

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
    bar: "bg-rose-600",
    fill: "#be123c",
  },
  HIGH: {
    bg: "bg-red-500/10",
    text: "text-red-700",
    border: "border-red-200",
    bar: "bg-red-600",
    fill: "hsl(var(--destructive))",
  },
  MEDIUM: {
    bg: "bg-amber-500/10",
    text: "text-amber-700",
    border: "border-amber-200",
    bar: "bg-amber-500",
    fill: "var(--chart-4)",
  },
  LOW: {
    bg: "bg-blue-500/10",
    text: "text-blue-700",
    border: "border-blue-200",
    bar: "bg-blue-600",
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
  const [overviewStats, setOverviewStats] = useState<OverviewStats | null>(null)
  const [loading, setLoading] = useState(true)
  const [error, setError] = useState<string | null>(null)

  useEffect(() => {
    const loadData = async () => {
      try {
        setLoading(true)
        setError(null)

        const [auditRes, overviewRes] = await Promise.all([
          fetchJSON<AuditSummary>(
            `/projects/${projectId}/audit/summary`,
          ),
          fetchJSON<OverviewStats>(
            `/projects/${projectId}/stats/overview`,
          ),
        ])

        if (!auditRes.error && auditRes.data) {
          setAuditSummary(auditRes.data)
          setOverviewStats(!overviewRes.error && overviewRes.data ? overviewRes.data : null)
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

  // Use backend counts when available - sum critical+high into one bucket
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
  const hiddenRecommendations =
    auditSummary?.action_suppressed_total ?? Math.max(0, candidateRecommendations - surfacedRecommendations)
  const issueVisibility = auditSummary?.issue_visibility
  const hiddenIssuesTotal = issueVisibility?.hidden_issues_total ?? auditSummary?.suppressed_issues_total ?? 0
  const unreliableAuditPages = issueVisibility?.unreliable_pages ?? auditSummary?.unreliable_audit_pages ?? 0

  const healthScore = overviewStats?.seo_health_score ?? auditSummary?.audit_score ?? 0
  const totalVisibleIssues = issues.reduce((sum, issue) => sum + issue.count, 0)
  const maxIssueCount = Math.max(1, ...issues.map((issue) => issue.count))
  const hiddenShare = candidateRecommendations > 0
    ? Math.round((hiddenRecommendations / candidateRecommendations) * 100)
    : 0
  const readyShare = candidateRecommendations > 0
    ? Math.round((surfacedRecommendations / candidateRecommendations) * 100)
    : 0
  const mergedFindings = Math.max(0, candidateRecommendations - hiddenRecommendations - surfacedRecommendations)
  const mergedShare = candidateRecommendations > 0
    ? Math.round((mergedFindings / candidateRecommendations) * 100)
    : 0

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
      <div className="grid grid-cols-1 gap-4 sm:grid-cols-2 xl:grid-cols-7">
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
                <CardTitle className="text-sm font-medium">Site Health Score</CardTitle>
                <ShieldCheck className="h-4 w-4 text-green-600" />
              </CardHeader>
              <CardContent>
                <div
                  className={`text-3xl font-bold font-data ${
                    healthScore >= 70
                      ? "text-green-600"
                      : healthScore >= 40
                        ? "text-amber-600"
                        : "text-red-600"
                  }`}
                >
                  {healthScore}
                </div>
                <Progress value={healthScore} className="mt-2 h-1.5" />
                <p className="mt-2 text-xs text-muted-foreground">Matches the Summary score</p>
              </CardContent>
            </Card>

            <Card className="xl:col-span-2">
              <CardHeader className="flex flex-row items-center justify-between space-y-0 pb-2">
                <CardTitle className="text-sm font-medium">Ready to Review</CardTitle>
                <AlertCircle className="h-4 w-4 text-muted-foreground" />
              </CardHeader>
              <CardContent>
                <div className="text-3xl font-bold font-data">{surfacedRecommendations}</div>
                <p className="mt-1 text-xs text-muted-foreground">Issues worth checking from the latest audit</p>
                <div className="mt-3">
                  <div className="mb-1 flex items-center justify-between gap-3 text-xs text-muted-foreground">
                    <span>Kept after quality check</span>
                    <span className="font-medium text-foreground">{readyShare}%</span>
                  </div>
                  <div className="h-2 overflow-hidden rounded-full bg-muted">
                    <div className="h-full rounded-full bg-green-600" style={{ width: `${readyShare}%` }} />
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
                <p className="mt-1 text-xs text-muted-foreground">Pages blocked from Google search</p>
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
            <CardTitle className="text-base">Google Indexing Status</CardTitle>
            <CardDescription>How many pages Google can index from the latest audit</CardDescription>
          </CardHeader>
          <CardContent className="grid grid-cols-1 gap-3 sm:grid-cols-3">
            <div className="rounded-lg border border-rose-300 bg-rose-600/10 p-4">
              <p className="text-xs font-medium uppercase tracking-wide text-rose-800">Blocked from Google</p>
              <p className="mt-2 text-3xl font-bold font-data text-rose-800">{blockedPages}</p>
            </div>
            <div className="rounded-lg border border-amber-200 bg-amber-500/10 p-4">
              <p className="text-xs font-medium uppercase tracking-wide text-amber-800">Needs attention</p>
              <p className="mt-2 text-3xl font-bold font-data text-amber-700">{atRiskPages}</p>
            </div>
            <div className="rounded-lg border border-green-200 bg-green-500/10 p-4">
              <p className="text-xs font-medium uppercase tracking-wide text-green-800">Can be indexed</p>
              <p className="mt-2 text-3xl font-bold font-data text-green-700">{indexablePages}</p>
            </div>
          </CardContent>
        </Card>
      ) : null}

      <div className="grid grid-cols-1 gap-6 lg:grid-cols-2">
        <Card>
          <CardHeader>
            <CardTitle className="text-base">Issue Categories</CardTitle>
            <CardDescription>Where the latest audit found the most work</CardDescription>
          </CardHeader>
          <CardContent>
            {loading ? (
              <Skeleton className="h-64 w-full" />
            ) : issues.length === 0 ? (
              <div className="py-12 text-center">
                <CheckCircle2 className="mx-auto mb-3 h-10 w-10 text-green-500" />
                <p className="text-sm text-muted-foreground">No issue categories were found in the latest audit.</p>
              </div>
            ) : (
              <div className="space-y-3">
                {issues.slice(0, 8).map((issue) => {
                  const colors = SEVERITY_COLORS[issue.severity]
                  const width = Math.max(4, Math.round((issue.count / maxIssueCount) * 100))
                  const share = totalVisibleIssues > 0 ? Math.round((issue.count / totalVisibleIssues) * 100) : 0
                  return (
                    <div key={issue.type} className="rounded-lg border border-border bg-background p-3">
                      <div className="flex items-start justify-between gap-3">
                        <div className="min-w-0">
                          <div className="flex flex-wrap items-center gap-2">
                            <Badge variant="outline" className={`shrink-0 text-[10px] ${colors.border} ${colors.text}`}>
                              {severityLabel(issue.severity)}
                            </Badge>
                            <p className="text-sm font-medium leading-5">{issue.label}</p>
                          </div>
                          <p className="mt-1 text-xs text-muted-foreground">
                            {issue.affectedUrls} page{issue.affectedUrls !== 1 ? "s" : ""} affected - {share}% of listed issues
                          </p>
                        </div>
                        <p className="shrink-0 text-lg font-bold font-data">{issue.count}</p>
                      </div>
                      <div className="mt-3 h-2 rounded-full bg-muted">
                        <div className={`h-full rounded-full ${colors.bar}`} style={{ width: `${width}%` }} />
                      </div>
                    </div>
                  )
                })}
              </div>
            )}
          </CardContent>
        </Card>

        <Card>
          <CardHeader>
            <CardTitle className="text-base">Audit Results</CardTitle>
            <CardDescription>What the audit found, grouped, and kept for review</CardDescription>
          </CardHeader>
          <CardContent>
            {loading ? (
              <div className="space-y-2">
                {[...Array(5)].map((_, i) => (
                  <Skeleton key={i} className="h-12 w-full" />
                ))}
              </div>
            ) : candidateRecommendations === 0 ? (
              <div className="py-12 text-center">
                <CheckCircle2 className="mx-auto mb-3 h-10 w-10 text-green-500" />
                <p className="text-sm text-muted-foreground">The latest audit did not find anything that needs review.</p>
              </div>
            ) : (
              <div className="space-y-4">
                <div className="grid grid-cols-2 gap-3 sm:grid-cols-4">
                  <div className="rounded-lg border border-border bg-muted/20 p-3">
                    <p className="text-[10px] uppercase tracking-wide text-muted-foreground">Found by audit</p>
                    <p className="mt-2 text-2xl font-bold font-data">{candidateRecommendations}</p>
                  </div>
                  <div className="rounded-lg border border-blue-200 bg-blue-500/10 p-3">
                    <p className="text-[10px] uppercase tracking-wide text-blue-900">Grouped together</p>
                    <p className="mt-2 text-2xl font-bold font-data text-blue-800">{mergedFindings}</p>
                  </div>
                  <div className="rounded-lg border border-amber-200 bg-amber-500/10 p-3">
                    <p className="text-[10px] uppercase tracking-wide text-amber-800">Hidden by safety checks</p>
                    <p className="mt-2 text-2xl font-bold font-data text-amber-700">{hiddenRecommendations}</p>
                  </div>
                  <div className="rounded-lg border border-green-200 bg-green-500/10 p-3">
                    <p className="text-[10px] uppercase tracking-wide text-green-800">Ready to review</p>
                    <p className="mt-2 text-2xl font-bold font-data text-green-700">{surfacedRecommendations}</p>
                  </div>
                </div>

                <div className="rounded-lg border border-border p-4">
                  <div className="mb-2 flex items-center justify-between gap-3">
                    <p className="text-sm font-medium">Quality check result</p>
                    <Badge variant="outline">{readyShare}% kept for review</Badge>
                  </div>
                  <div className="h-2 overflow-hidden rounded-full bg-muted">
                    <div className="h-full rounded-full bg-green-600" style={{ width: `${readyShare}%` }} />
                  </div>
                  <p className="mt-3 text-xs leading-5 text-muted-foreground">
                    {mergedShare}% of detected issues were grouped into broader review items and {hiddenShare}% are not
                    hidden because the evidence is weak, duplicated, outdated, or risky. Items kept for review are the ones to inspect.
                  </p>
                </div>

                {hiddenIssuesTotal > 0 || unreliableAuditPages > 0 ? (
                  <div className="rounded-lg border border-amber-200 bg-amber-500/10 p-4">
                    <p className="text-sm font-medium text-amber-900">Audit quality note</p>
                    <p className="mt-1 text-sm leading-6 text-amber-900/80">
                      {hiddenIssuesTotal > 0
                        ? `${hiddenIssuesTotal} page issue${hiddenIssuesTotal !== 1 ? "s were" : " was"} hidden because the audit evidence was not reliable enough.`
                        : "Some audit evidence was not reliable enough for page-level fixes."}
                      {unreliableAuditPages > 0
                        ? ` ${unreliableAuditPages} page${unreliableAuditPages !== 1 ? "s need" : " needs"} a cleaner crawl before those findings should be reviewed.`
                        : ""}
                    </p>
                    {issueVisibility?.hidden_by_reason?.length ? (
                      <div className="mt-3 flex flex-wrap gap-2">
                        {issueVisibility.hidden_by_reason.map((reason) => (
                          <Badge key={reason.code} variant="outline" className="border-amber-200 bg-background text-amber-900">
                            {reason.label}: {reason.count}
                          </Badge>
                        ))}
                      </div>
                    ) : null}
                  </div>
                ) : null}

                <div className="rounded-lg border border-blue-200 bg-blue-500/10 p-4">
                  <p className="text-sm font-medium text-blue-900">Recommended next step</p>
                  <p className="mt-1 text-sm leading-6 text-blue-900/80">
                    Start with the largest category on the left, then review the kept items in the Recommendations tab.
                    Items hidden by safety checks should stay out of the user workflow unless advanced diagnostics are open.
                  </p>
                </div>
              </div>
            )}
          </CardContent>
        </Card>
      </div>
    </div>
  )
}
