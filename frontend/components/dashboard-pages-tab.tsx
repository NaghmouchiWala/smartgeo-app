"use client"

import { type ReactNode, useEffect, useState } from "react"
import { Card, CardContent, CardHeader, CardTitle } from "@/components/ui/card"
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

interface PageItem {
  id: string
  url: string
  title: string
  health_status: "good" | "warning" | "critical"
  issues_count: number
  seo_score: number
  clicks: number
  impressions: number
  position: number
  last_crawled?: string
}

interface PagesSummary {
  healthy: number
  needs_attention: number
  urgent: number
}

interface ProjectPagesResponse {
  items: PageItem[]
  total: number
  limit: number
  offset: number
  summary?: PagesSummary
}

type SortField = "seo_score" | "clicks" | "impressions" | "position" | "issues_count"

const PAGE_SIZE = 15

function getHealthBadge(healthStatus: PageItem["health_status"]) {
  if (healthStatus === "good") {
    return {
      label: "Healthy",
      variant: "outline" as const,
      className: "border-green-500/40 text-green-600 bg-green-500/10",
    }
  }
  if (healthStatus === "warning") {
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

export function DashboardPagesTab({
  projectId,
  onNavigateToCrawl,
  refreshTrigger = 0,
}: {
  projectId: string
  onNavigateToCrawl: () => void
  refreshTrigger?: number
}) {
  const [pages, setPages] = useState<PageItem[]>([])
  const [summary, setSummary] = useState<PagesSummary>({ healthy: 0, needs_attention: 0, urgent: 0 })
  const [totalPagesCount, setTotalPagesCount] = useState(0)
  const [loading, setLoading] = useState(true)
  const [error, setError] = useState<string | null>(null)
  const [searchQuery, setSearchQuery] = useState("")
  const [debouncedSearchQuery, setDebouncedSearchQuery] = useState("")
  const [sortField, setSortField] = useState<SortField>("seo_score")
  const [sortAsc, setSortAsc] = useState(false)
  const [currentPage, setCurrentPage] = useState(1)

  useEffect(() => {
    const timeout = window.setTimeout(() => {
      setDebouncedSearchQuery(searchQuery.trim())
    }, 300)
    return () => window.clearTimeout(timeout)
  }, [searchQuery])

  useEffect(() => {
    setCurrentPage(1)
  }, [debouncedSearchQuery, sortField, sortAsc])

  useEffect(() => {
    const loadData = async () => {
      try {
        setLoading(true)
        setError(null)

        const response = await fetchJSON<ProjectPagesResponse>(`/projects/${projectId}/pages`, {
          limit: PAGE_SIZE,
          offset: (currentPage - 1) * PAGE_SIZE,
          search: debouncedSearchQuery,
          sort_by: sortField,
          order: sortAsc ? "asc" : "desc",
        })

        if (response.error || !response.data) {
          throw new Error(response.error || "Failed to load pages")
        }

        setPages(response.data.items ?? [])
        setTotalPagesCount(response.data.total ?? 0)
        setSummary(response.data.summary ?? { healthy: 0, needs_attention: 0, urgent: 0 })
      } catch (err) {
        setError(err instanceof Error ? err.message : "Failed to load pages")
      } finally {
        setLoading(false)
      }
    }

    void loadData()
  }, [currentPage, debouncedSearchQuery, projectId, sortAsc, sortField, refreshTrigger])

  const totalPages = Math.ceil(Math.max(totalPagesCount, 0) / PAGE_SIZE)
  const safePage = Math.min(Math.max(currentPage, 1), Math.max(totalPages, 1))

  useEffect(() => {
    if (currentPage !== safePage) {
      setCurrentPage(safePage)
    }
  }, [currentPage, safePage])

  const handleSort = (field: SortField) => {
    setCurrentPage(1)
    if (sortField === field) {
      setSortAsc(!sortAsc)
    } else {
      setSortField(field)
      setSortAsc(false)
    }
  }

  const SortButton = ({ field, children }: { field: SortField; children: ReactNode }) => (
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
                <div className="text-2xl font-bold font-data text-green-600">{summary.healthy}</div>
                <p className="text-xs text-muted-foreground">Score 80+</p>
              </CardContent>
            </Card>

            <Card>
              <CardHeader className="flex flex-row items-center justify-between space-y-0 pb-2">
                <CardTitle className="text-sm font-medium">Needs Attention</CardTitle>
                <AlertTriangle className="h-4 w-4 text-amber-600" />
              </CardHeader>
              <CardContent>
                <div className="text-2xl font-bold font-data text-amber-600">{summary.needs_attention}</div>
                <p className="text-xs text-muted-foreground">Score 60-79</p>
              </CardContent>
            </Card>

            <Card>
              <CardHeader className="flex flex-row items-center justify-between space-y-0 pb-2">
                <CardTitle className="text-sm font-medium">Urgent</CardTitle>
                <AlertCircle className="h-4 w-4 text-red-600" />
              </CardHeader>
              <CardContent>
                <div className="text-2xl font-bold font-data text-red-600">{summary.urgent}</div>
                <p className="text-xs text-muted-foreground">Score {"<"} 60</p>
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
          onChange={(e) => setSearchQuery(e.target.value)}
          className="pl-10"
        />
      </div>

      <Card>
        <CardHeader className="pb-3">
          <div className="flex items-center justify-between">
            <div>
              <CardTitle className="text-base">Pages Performance</CardTitle>
              <CardTitle className="text-sm font-normal text-muted-foreground">{totalPagesCount} pages tracked</CardTitle>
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
          ) : pages.length === 0 ? (
            <AppEmptyState
              icon={FileText}
              title="No pages found"
              description={
                debouncedSearchQuery
                  ? "No pages match your search. Try a different query."
                  : "Run a site scan to discover and score your pages."
              }
              actionLabel={!debouncedSearchQuery ? "Start Site Scan" : undefined}
              onAction={!debouncedSearchQuery ? onNavigateToCrawl : undefined}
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
                    {pages.map((page) => {
                      const health = getHealthBadge(page.health_status)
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
                    (<span className="font-data tabular-nums">{totalPagesCount}</span> total)
                  </p>
                  <div className="flex gap-1">
                    <Button
                      variant="outline"
                      size="sm"
                      onClick={() => setCurrentPage((page) => Math.max(1, page - 1))}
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
                      onClick={() => setCurrentPage((page) => Math.min(totalPages, page + 1))}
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
