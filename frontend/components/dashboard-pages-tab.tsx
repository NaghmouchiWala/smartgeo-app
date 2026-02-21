"use client"

import { useEffect, useMemo, useState } from "react"
import { Card, CardContent, CardDescription, CardHeader, CardTitle } from "@/components/ui/card"
import { Badge } from "@/components/ui/badge"
import { Input } from "@/components/ui/input"
import { Button } from "@/components/ui/button"
import { Skeleton } from "@/components/ui/skeleton"
import { fetchJSON } from "@/lib/api-client"
import {
  Search,
  ArrowUpDown,
  ChevronLeft,
  ChevronRight,
  FileText,
  AlertTriangle,
  CheckCircle2,
  AlertCircle,
} from "lucide-react"
import { AppEmptyState } from "@/components/empty-state"

interface RawPage {
  id: string
  url: string
  status_code?: number
  created_at?: string
  updated_at?: string
}

interface Page {
  id: string
  url: string
  title: string
  http_status: number
  issues_count: number
  seo_score: number
  clicks: number
  impressions: number
  position: number
  last_crawled: string
}

interface PagesResponse {
  items: RawPage[]
}

interface AuditItem {
  page_id: string
  score?: number
  issues?: unknown[]
  issues_count?: number
}

interface AuditsResponse {
  items: AuditItem[]
}

interface Action {
  page_id: string
  status: "PROPOSED" | "APPROVED" | "REJECTED" | "APPLIED"
  gsc_metrics?: {
    clicks?: number
    impressions?: number
    position?: number
  }
}

interface ActionsResponse {
  items: Action[]
}

type SortField = "seo_score" | "clicks" | "impressions" | "position" | "issues_count"

const PAGE_SIZE = 15

function getHealthBadge(score: number) {
  if (score >= 80) {
    return {
      label: "Healthy",
      variant: "outline" as const,
      className: "border-green-500/40 text-green-600 bg-green-500/10",
    }
  }
  if (score >= 60) {
    return {
      label: "Needs attention",
      variant: "outline" as const,
      className: "border-amber-500/40 text-amber-600 bg-amber-500/10",
    }
  }
  return {
    label: "Urgent",
    variant: "destructive" as const,
    className: "",
  }
}

function getScoreColor(score: number) {
  if (score >= 80) return "text-green-600"
  if (score >= 60) return "text-amber-600"
  return "text-red-600"
}

function deriveTitleFromUrl(url: string): string {
  try {
    const parsed = new URL(url)
    const cleanPath = parsed.pathname.replace(/\/+$/, "")
    if (!cleanPath || cleanPath === "/") {
      return parsed.hostname
    }
    const segment = cleanPath.split("/").filter(Boolean).pop() ?? parsed.hostname
    const normalized = decodeURIComponent(segment).replace(/[-_]/g, " ").trim()
    return normalized ? normalized.charAt(0).toUpperCase() + normalized.slice(1) : parsed.hostname
  } catch {
    return url
  }
}

function inferScoreFromStatus(statusCode?: number): number {
  if (!statusCode) return 60
  if (statusCode >= 200 && statusCode < 300) return 80
  if (statusCode >= 300 && statusCode < 400) return 70
  if (statusCode >= 400 && statusCode < 500) return 45
  if (statusCode >= 500) return 35
  return 60
}

export function DashboardPagesTab({
  projectId,
  onNavigateToCrawl,
}: {
  projectId: string
  onNavigateToCrawl: () => void
}) {
  const [rawPages, setRawPages] = useState<RawPage[]>([])
  const [audits, setAudits] = useState<AuditItem[]>([])
  const [actions, setActions] = useState<Action[]>([])
  const [loading, setLoading] = useState(true)
  const [error, setError] = useState<string | null>(null)
  const [searchQuery, setSearchQuery] = useState("")
  const [sortField, setSortField] = useState<SortField>("seo_score")
  const [sortAsc, setSortAsc] = useState(false)
  const [currentPage, setCurrentPage] = useState(1)

  useEffect(() => {
    const loadData = async () => {
      try {
        setLoading(true)
        setError(null)

        const pageResPromise = fetchJSON<PagesResponse>("/pages/", {
          project_id: projectId,
          limit: 500,
          offset: 0,
        })

        const auditResPromise = fetchJSON<AuditsResponse>("/audit/", {
          project_id: projectId,
          limit: 500,
          offset: 0,
          include_details: false,
        })

        const scopedActionsPromise = fetchJSON<ActionsResponse>(
          `/projects/${projectId}/actions/prioritized`,
          {
            status: "ALL",
            limit: 500,
            offset: 0,
          },
        )

        const [pageRes, auditRes, scopedActionsRes] = await Promise.all([
          pageResPromise,
          auditResPromise,
          scopedActionsPromise,
        ])

        if (pageRes.error) {
          throw new Error(pageRes.error)
        }

        setRawPages(pageRes.data?.items ?? [])
        setAudits(auditRes.error ? [] : (auditRes.data?.items ?? []))

        if (scopedActionsRes.error) {
          throw new Error(scopedActionsRes.error)
        }
        setActions(scopedActionsRes.data?.items ?? [])
      } catch (err) {
        setError(err instanceof Error ? err.message : "Failed to load pages")
      } finally {
        setLoading(false)
      }
    }

    void loadData()
  }, [projectId])

  const pages = useMemo<Page[]>(() => {
    const auditByPageId = new Map<string, AuditItem>()
    audits.forEach((audit) => {
      auditByPageId.set(audit.page_id, audit)
    })

    const proposedCountByPageId = new Map<string, number>()
    const metricsByPageId = new Map<string, { clicks: number; impressions: number; positions: number[] }>()

    actions.forEach((action) => {
      if (action.status === "PROPOSED") {
        proposedCountByPageId.set(action.page_id, (proposedCountByPageId.get(action.page_id) || 0) + 1)
      }

      const existing = metricsByPageId.get(action.page_id) || { clicks: 0, impressions: 0, positions: [] }
      existing.clicks += action.gsc_metrics?.clicks || 0
      existing.impressions += action.gsc_metrics?.impressions || 0
      if (typeof action.gsc_metrics?.position === "number") {
        existing.positions.push(action.gsc_metrics.position)
      }
      metricsByPageId.set(action.page_id, existing)
    })

    return rawPages.map((rawPage) => {
      const audit = auditByPageId.get(rawPage.id)
      const issuesFromAudit = typeof audit?.issues_count === "number"
        ? audit.issues_count
        : (Array.isArray(audit?.issues) ? audit.issues.length : 0)
      const issuesFromActions = proposedCountByPageId.get(rawPage.id) || 0
      const issuesCount = Math.max(issuesFromAudit, issuesFromActions)

      const scoreFromAudit = typeof audit?.score === "number" ? Math.round(audit.score) : null
      const seoScore = scoreFromAudit ?? inferScoreFromStatus(rawPage.status_code)

      const metrics = metricsByPageId.get(rawPage.id)
      const position = metrics?.positions?.length
        ? metrics.positions.reduce((sum, value) => sum + value, 0) / metrics.positions.length
        : 0

      return {
        id: rawPage.id,
        url: rawPage.url,
        title: deriveTitleFromUrl(rawPage.url),
        http_status: rawPage.status_code ?? 0,
        issues_count: issuesCount,
        seo_score: seoScore,
        clicks: metrics?.clicks ?? 0,
        impressions: metrics?.impressions ?? 0,
        position,
        last_crawled: rawPage.updated_at || rawPage.created_at || "",
      }
    })
  }, [actions, audits, rawPages])

  const filteredPages = useMemo(() => {
    let filtered = [...pages]

    if (searchQuery) {
      const q = searchQuery.toLowerCase()
      filtered = filtered.filter((p) => p.url.toLowerCase().includes(q) || p.title.toLowerCase().includes(q))
    }

    filtered.sort((a, b) => {
      const aVal = a[sortField]
      const bVal = b[sortField]

      if (sortField === "position") {
        const safeA = typeof aVal === "number" ? aVal : 0
        const safeB = typeof bVal === "number" ? bVal : 0
        return sortAsc ? safeA - safeB : safeB - safeA
      }

      return sortAsc
        ? Number(aVal) - Number(bVal)
        : Number(bVal) - Number(aVal)
    })

    return filtered
  }, [pages, searchQuery, sortField, sortAsc])

  const totalPages = Math.ceil(filteredPages.length / PAGE_SIZE)
  const safePage = Math.min(Math.max(currentPage, 1), Math.max(totalPages, 1))
  const paginatedPages = filteredPages.slice((safePage - 1) * PAGE_SIZE, safePage * PAGE_SIZE)

  const goodCount = pages.filter((p) => p.seo_score >= 80).length
  const warningCount = pages.filter((p) => p.seo_score >= 60 && p.seo_score < 80).length
  const criticalCount = pages.filter((p) => p.seo_score < 60).length

  const handleSort = (field: SortField) => {
    setCurrentPage(1)
    if (sortField === field) {
      setSortAsc(!sortAsc)
    } else {
      setSortField(field)
      setSortAsc(false)
    }
  }

  const SortButton = ({ field, children }: { field: SortField; children: React.ReactNode }) => (
    <button
      onClick={() => handleSort(field)}
      className={`flex items-center gap-1 text-xs font-medium uppercase transition-colors ${
        sortField === field ? "text-foreground" : "text-muted-foreground"
      } hover:text-foreground`}
    >
      {children}
      {sortField === field ? <ArrowUpDown className="h-3 w-3" /> : null}
    </button>
  )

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
      <div className="grid grid-cols-1 gap-4 sm:grid-cols-3">
        {loading ? (
          [...Array(3)].map((_, i) => (
            <Card key={i}>
              <CardHeader>
                <Skeleton className="mb-2 h-4 w-20" />
                <Skeleton className="h-8 w-12" />
              </CardHeader>
            </Card>
          ))
        ) : (
          <>
            <Card>
              <CardHeader className="flex flex-row items-center justify-between space-y-0 pb-2">
                <CardTitle className="text-sm font-medium">Healthy</CardTitle>
                <CheckCircle2 className="h-4 w-4 text-green-600" />
              </CardHeader>
              <CardContent>
                <div className="text-2xl font-bold font-data text-green-600">{goodCount}</div>
                <p className="text-xs text-muted-foreground">Score 80+</p>
              </CardContent>
            </Card>

            <Card>
              <CardHeader className="flex flex-row items-center justify-between space-y-0 pb-2">
                <CardTitle className="text-sm font-medium">Needs Attention</CardTitle>
                <AlertTriangle className="h-4 w-4 text-amber-600" />
              </CardHeader>
              <CardContent>
                <div className="text-2xl font-bold font-data text-amber-600">{warningCount}</div>
                <p className="text-xs text-muted-foreground">Score 60-79</p>
              </CardContent>
            </Card>

            <Card>
              <CardHeader className="flex flex-row items-center justify-between space-y-0 pb-2">
                <CardTitle className="text-sm font-medium">Urgent</CardTitle>
                <AlertCircle className="h-4 w-4 text-red-600" />
              </CardHeader>
              <CardContent>
                <div className="text-2xl font-bold font-data text-red-600">{criticalCount}</div>
                <p className="text-xs text-muted-foreground">Score {'<'} 60</p>
              </CardContent>
            </Card>
          </>
        )}
      </div>

      <div className="relative">
        <Search className="absolute left-3 top-2.5 h-4 w-4 text-muted-foreground" />
        <Input
          placeholder="Search by URL or title..."
          value={searchQuery}
          onChange={(e) => {
            setSearchQuery(e.target.value)
            setCurrentPage(1)
          }}
          className="pl-10"
        />
      </div>

      <Card>
        <CardHeader className="pb-3">
          <div className="flex items-center justify-between">
            <div>
              <CardTitle className="text-base">Pages Performance</CardTitle>
              <CardDescription>{filteredPages.length} pages tracked</CardDescription>
            </div>
            <Button variant="outline" size="sm" onClick={onNavigateToCrawl}>
              Scan Site
            </Button>
          </div>
        </CardHeader>
        <CardContent>
          {loading ? (
            <div className="space-y-2">
              {[...Array(8)].map((_, i) => (
                <Skeleton key={i} className="h-12 w-full" />
              ))}
            </div>
          ) : paginatedPages.length === 0 ? (
            <AppEmptyState
              icon={FileText}
              title="No pages found"
              description={
                searchQuery
                  ? "No pages match your search. Try a different query."
                  : "Run a site scan to discover and score your pages."
              }
              actionLabel={!searchQuery ? "Start Site Scan" : undefined}
              onAction={!searchQuery ? onNavigateToCrawl : undefined}
            />
          ) : (
            <>
              <div className="overflow-x-auto">
                <table className="w-full text-sm">
                  <thead>
                    <tr className="border-b border-border">
                      <th className="px-2 py-3 text-left text-xs font-medium uppercase text-muted-foreground">
                        URL / Title
                      </th>
                      <th className="hidden px-2 py-3 text-center md:table-cell">Status</th>
                      <th className="px-2 py-3 text-right">
                        <SortButton field="seo_score">Score</SortButton>
                      </th>
                      <th className="hidden px-2 py-3 text-right lg:table-cell">
                        <SortButton field="clicks">Clicks</SortButton>
                      </th>
                      <th className="hidden px-2 py-3 text-right lg:table-cell">
                        <SortButton field="impressions">Impr.</SortButton>
                      </th>
                      <th className="hidden px-2 py-3 text-right md:table-cell">
                        <SortButton field="position">Pos.</SortButton>
                      </th>
                      <th className="hidden px-2 py-3 text-right lg:table-cell">
                        <SortButton field="issues_count">Issues</SortButton>
                      </th>
                    </tr>
                  </thead>
                  <tbody>
                    {paginatedPages.map((page) => {
                      const health = getHealthBadge(page.seo_score)
                      return (
                        <tr key={page.id} className="border-b border-border transition-colors hover:bg-muted/30">
                          <td className="max-w-xs px-2 py-3">
                            <p className="truncate text-sm font-medium" title={page.title}>
                              {page.title}
                            </p>
                            <p className="truncate font-mono text-xs text-muted-foreground" title={page.url}>
                              {page.url.replace(/^https?:\/\//, "")}
                            </p>
                          </td>
                          <td className="hidden px-2 py-3 text-center md:table-cell">
                            <Badge variant={health.variant} className={`text-xs ${health.className}`}>
                              {health.label}
                            </Badge>
                          </td>
                          <td className="px-2 py-3 text-right">
                            <span className={`text-lg font-bold font-data ${getScoreColor(page.seo_score)}`}>{page.seo_score}</span>
                          </td>
                          <td className="hidden px-2 py-3 text-right font-medium font-data tabular-nums lg:table-cell">
                            {page.clicks.toLocaleString()}
                          </td>
                          <td className="hidden px-2 py-3 text-right font-data tabular-nums lg:table-cell">
                            {page.impressions.toLocaleString()}
                          </td>
                          <td className="hidden px-2 py-3 text-right font-data tabular-nums md:table-cell">
                            {page.position > 0 ? page.position.toFixed(1) : "--"}
                          </td>
                          <td className="hidden px-2 py-3 text-right lg:table-cell">
                            {page.issues_count > 0 ? (
                              <Badge variant="secondary" className="text-xs">
                                {page.issues_count}
                              </Badge>
                            ) : (
                              <span className="text-xs text-muted-foreground">0</span>
                            )}
                          </td>
                        </tr>
                      )
                    })}
                  </tbody>
                </table>
              </div>

              {totalPages > 1 ? (
                <div className="mt-4 flex items-center justify-between border-t border-border pt-4">
                  <p className="text-xs text-muted-foreground">
                    Page <span className="font-data tabular-nums">{safePage}</span> of{" "}
                    <span className="font-data tabular-nums">{totalPages}</span>{" "}
                    (<span className="font-data tabular-nums">{filteredPages.length}</span> total)
                  </p>
                  <div className="flex gap-1">
                    <Button
                      variant="outline"
                      size="sm"
                      onClick={() => setCurrentPage((p) => Math.max(1, p - 1))}
                      disabled={safePage <= 1}
                    >
                      <ChevronLeft className="h-4 w-4" />
                    </Button>
                    {(() => {
                      const windowSize = 5
                      let start = Math.max(1, safePage - Math.floor(windowSize / 2))
                      const end = Math.min(totalPages, start + windowSize - 1)
                      start = Math.max(1, end - windowSize + 1)
                      return Array.from({ length: end - start + 1 }, (_, i) => {
                        const pageNumber = start + i
                        return (
                          <Button
                            key={pageNumber}
                            variant={safePage === pageNumber ? "default" : "outline"}
                            size="sm"
                            onClick={() => setCurrentPage(pageNumber)}
                            className="w-8 font-data tabular-nums"
                          >
                            {pageNumber}
                          </Button>
                        )
                      })
                    })()}
                    <Button
                      variant="outline"
                      size="sm"
                      onClick={() => setCurrentPage((p) => Math.min(totalPages, p + 1))}
                      disabled={safePage >= totalPages}
                    >
                      <ChevronRight className="h-4 w-4" />
                    </Button>
                  </div>
                </div>
              ) : null}
            </>
          )}
        </CardContent>
      </Card>
    </div>
  )
}
