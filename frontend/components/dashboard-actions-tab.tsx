"use client"

import { useEffect, useMemo, useState } from "react"
import { Card, CardContent, CardDescription, CardHeader, CardTitle } from "@/components/ui/card"
import { Badge } from "@/components/ui/badge"
import { Input } from "@/components/ui/input"
import { Button } from "@/components/ui/button"
import { fetchJSON } from "@/lib/api-client"
import { formatActionType } from "@/lib/constants"
import { Skeleton } from "@/components/ui/skeleton"
import { Tabs, TabsList, TabsTrigger } from "@/components/ui/tabs"
import { Select, SelectContent, SelectItem, SelectTrigger, SelectValue } from "@/components/ui/select"
import { ArrowUpDown, Search, Zap, CheckCircle2, XCircle, LayoutGrid, List, Loader2, ChevronDown, ChevronUp, ChevronLeft, ChevronRight } from "lucide-react"
import { AppEmptyState } from "@/components/empty-state"
import { StatusBadge } from "@/components/ui/status-badge"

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
  source?: string
  geo_score_context?: {
    score_key: string
    score_value: number
    threshold: number
    geo_total: number
  }
  payload?: {
    current?: string
    proposed?: string
  }
}

interface ActionsResponse {
  items: Action[]
  total?: number
  status_counts?: Record<string, number>
}

interface CountsResponse {
  by_status: Record<string, number>
  by_type: { type: string; count: number }[]
}

type SortField = "priority_score" | "updated_at" | "clicks"
type ViewMode = "list" | "grouped"

const STATUS_TABS = [
  { value: "ALL", label: "All" },
  { value: "PROPOSED", label: "To Review" },
  { value: "APPROVED", label: "Ready" },
  { value: "REJECTED", label: "Rejected" },
  { value: "APPLIED", label: "Published" },
] as const

const PAGE_SIZE = 50

type StatusFilter = (typeof STATUS_TABS)[number]["value"]

function priorityColor(score: number) {
  if (score >= 85) return "bg-red-500/15 text-red-700 border-red-200"
  if (score >= 65) return "bg-amber-500/15 text-amber-700 border-amber-200"
  return "bg-blue-500/10 text-blue-700 border-blue-200"
}

export function DashboardActionsTab({
  projectId,
  onActionClick,
  refreshTrigger = 0,
  onBatchApprove,
  onBatchReject,
  isProcessing = false,
}: {
  projectId: string
  onActionClick?: (action: Action) => void
  refreshTrigger?: number
  onBatchApprove?: (actionIds: string[]) => Promise<void>
  onBatchReject?: (actionIds: string[]) => Promise<void>
  isProcessing?: boolean
}) {
  const [actions, setActions] = useState<Action[]>([])
  const [statusFilter, setStatusFilter] = useState<StatusFilter>("ALL")
  const [searchQuery, setSearchQuery] = useState("")
  const [sortField, setSortField] = useState<SortField>("priority_score")
  const [sortAsc, setSortAsc] = useState(false)
  const [loading, setLoading] = useState(true)
  const [error, setError] = useState<string | null>(null)
  const [viewMode, setViewMode] = useState<ViewMode>("list")
  const [processingGroup, setProcessingGroup] = useState<string | null>(null)
  const [expandedGroups, setExpandedGroups] = useState<Set<string>>(new Set())
  const [statusCounts, setStatusCounts] = useState<Record<string, number>>({})
  const [totalFromServer, setTotalFromServer] = useState(0)
  const [currentPage, setCurrentPage] = useState(1)

  // Fetch fast status counts (lightweight aggregation — no full data)
  useEffect(() => {
    const loadCounts = async () => {
      const res = await fetchJSON<CountsResponse>("/actions/counts", { project_id: projectId })
      if (res.data) {
        setStatusCounts(res.data.by_status)
      }
    }
    void loadCounts()
  }, [projectId, refreshTrigger])

  // Fetch actions when status filter or page changes (server-side)
  useEffect(() => {
    const loadActions = async () => {
      try {
        setLoading(true)
        setError(null)
        const serverStatus = statusFilter === "ALL" ? "ALL" : statusFilter
        const res = await fetchJSON<ActionsResponse>(
          `/projects/${projectId}/actions/prioritized`,
          {
            status: serverStatus,
            limit: 2000,
            offset: 0,
          },
        )
        if (res.error) {
          throw new Error(res.error)
        }
        setActions(res.data?.items || [])
        setTotalFromServer(res.data?.total ?? res.data?.items?.length ?? 0)
        // Update counts from response if available
        if (res.data?.status_counts) {
          setStatusCounts(res.data.status_counts)
        }
      } catch (err) {
        setError(err instanceof Error ? err.message : "Failed to load actions")
      } finally {
        setLoading(false)
      }
    }

    setCurrentPage(1)
    void loadActions()
  }, [projectId, statusFilter, refreshTrigger])

  const activeStatusLabel = useMemo(
    () => STATUS_TABS.find((tab) => tab.value === statusFilter)?.label ?? statusFilter,
    [statusFilter],
  )

  // Client-side search + sort on already-filtered-by-status data
  const filteredActions = useMemo(() => {
    let filtered = [...actions]

    if (searchQuery) {
      const q = searchQuery.toLowerCase()
      filtered = filtered.filter(
        (action) =>
          action.url.toLowerCase().includes(q) ||
          action.type.toLowerCase().includes(q) ||
          (action.rationale && action.rationale.toLowerCase().includes(q)),
      )
    }

    filtered.sort((a, b) => {
      let aVal: number
      let bVal: number

      if (sortField === "priority_score") {
        aVal = a.priority_score
        bVal = b.priority_score
      } else if (sortField === "clicks") {
        aVal = a.gsc_metrics?.clicks || 0
        bVal = b.gsc_metrics?.clicks || 0
      } else {
        aVal = new Date(a.updated_at).getTime()
        bVal = new Date(b.updated_at).getTime()
      }

      return sortAsc ? aVal - bVal : bVal - aVal
    })

    return filtered
  }, [actions, searchQuery, sortField, sortAsc])

  // Pagination for list view
  const totalPages = Math.ceil(filteredActions.length / PAGE_SIZE)
  const safePage = Math.min(Math.max(currentPage, 1), Math.max(totalPages, 1))
  const paginatedActions = viewMode === "list"
    ? filteredActions.slice((safePage - 1) * PAGE_SIZE, safePage * PAGE_SIZE)
    : filteredActions

  // Group actions by type for the grouped view
  const groupedActions = useMemo(() => {
    const groups: Record<string, Action[]> = {}
    for (const action of filteredActions) {
      const type = action.type
      if (!groups[type]) groups[type] = []
      groups[type].push(action)
    }
    // Sort groups by total priority (highest first)
    return Object.entries(groups).sort(
      ([, a], [, b]) => {
        const sumA = a.reduce((s, act) => s + act.priority_score, 0)
        const sumB = b.reduce((s, act) => s + act.priority_score, 0)
        return sumB - sumA
      },
    )
  }, [filteredActions])

  const handleBatchApproveGroup = async (type: string) => {
    if (!onBatchApprove) return
    const ids = filteredActions
      .filter((a) => a.type === type && a.status === "PROPOSED")
      .map((a) => a.id)
    if (ids.length === 0) return
    setProcessingGroup(type)
    await onBatchApprove(ids)
    setProcessingGroup(null)
  }

  const handleBatchRejectGroup = async (type: string) => {
    if (!onBatchReject) return
    const ids = filteredActions
      .filter((a) => a.type === type && a.status === "PROPOSED")
      .map((a) => a.id)
    if (ids.length === 0) return
    setProcessingGroup(type)
    await onBatchReject(ids)
    setProcessingGroup(null)
  }

  const handleBatchApproveAll = async () => {
    if (!onBatchApprove) return
    const ids = filteredActions
      .filter((a) => a.status === "PROPOSED")
      .map((a) => a.id)
    if (ids.length === 0) return
    setProcessingGroup("__ALL__")
    await onBatchApprove(ids)
    setProcessingGroup(null)
  }

  const proposedCount = useMemo(
    () => filteredActions.filter((a) => a.status === "PROPOSED").length,
    [filteredActions],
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
      <Tabs value={statusFilter} onValueChange={(value) => setStatusFilter(value as StatusFilter)}>
        <TabsList>
          {STATUS_TABS.map((tab) => (
            <TabsTrigger key={tab.value} value={tab.value} className="gap-1.5">
              {tab.label}
              {!loading && statusCounts[tab.value] !== undefined ? (
                <span className="ml-1 rounded-full bg-muted px-1.5 py-0.5 text-[10px] font-semibold">
                  {statusCounts[tab.value] || 0}
                </span>
              ) : null}
            </TabsTrigger>
          ))}
        </TabsList>
      </Tabs>

      <div className="flex flex-col gap-3 sm:flex-row">
        <div className="relative flex-1">
          <Search className="absolute left-3 top-2.5 h-4 w-4 text-muted-foreground" />
          <Input
            placeholder="Search page URL or recommendation..."
            value={searchQuery}
            onChange={(e) => setSearchQuery(e.target.value)}
            className="pl-10"
          />
        </div>

        <div className="flex gap-2">
          <Select value={sortField} onValueChange={(value) => setSortField(value as SortField)}>
            <SelectTrigger className="w-40">
              <SelectValue placeholder="Sort by" />
            </SelectTrigger>
            <SelectContent>
              <SelectItem value="priority_score">Impact score</SelectItem>
              <SelectItem value="clicks">Traffic</SelectItem>
              <SelectItem value="updated_at">Recent updates</SelectItem>
            </SelectContent>
          </Select>
          <Button
            variant="outline"
            size="icon"
            onClick={() => setSortAsc(!sortAsc)}
            title={sortAsc ? "Ascending" : "Descending"}
          >
            <ArrowUpDown className="h-4 w-4" />
          </Button>
          <div className="flex rounded-md border border-border">
            <Button
              variant={viewMode === "list" ? "secondary" : "ghost"}
              size="icon"
              className="rounded-r-none border-0"
              onClick={() => setViewMode("list")}
              title="List view"
            >
              <List className="h-4 w-4" />
            </Button>
            <Button
              variant={viewMode === "grouped" ? "secondary" : "ghost"}
              size="icon"
              className="rounded-l-none border-0"
              onClick={() => setViewMode("grouped")}
              title="Group by type"
            >
              <LayoutGrid className="h-4 w-4" />
            </Button>
          </div>
        </div>
      </div>

      {/* Batch approve all banner */}
      {proposedCount > 0 && onBatchApprove && viewMode === "grouped" && (
        <div className="flex items-center justify-between rounded-lg border border-primary/20 bg-primary/5 px-4 py-3">
          <p className="text-sm text-foreground">
            <span className="font-data tabular-nums font-semibold">{proposedCount}</span>{" "}
            action{proposedCount !== 1 ? "s" : ""} pending review
          </p>
          <Button
            size="sm"
            className="gap-1.5"
            disabled={isProcessing}
            onClick={handleBatchApproveAll}
          >
            {processingGroup === "__ALL__" ? (
              <Loader2 className="h-3.5 w-3.5 animate-spin" />
            ) : (
              <CheckCircle2 className="h-3.5 w-3.5" />
            )}
            Approve all {proposedCount}
          </Button>
        </div>
      )}

      <Card>
        <CardHeader className="pb-3">
          <CardTitle className="text-base">Recommended Improvements</CardTitle>
          <CardDescription>
            <span className="font-data tabular-nums">{totalFromServer || filteredActions.length}</span>{" "}
            recommendation{(totalFromServer || filteredActions.length) !== 1 ? "s" : ""}{" "}
            {statusFilter !== "ALL" ? `(${activeStatusLabel.toLowerCase()})` : ""}
            {viewMode === "grouped" && groupedActions.length > 0 && (
              <> &middot; {groupedActions.length} type{groupedActions.length !== 1 ? "s" : ""}</>
            )}
          </CardDescription>
        </CardHeader>
        <CardContent>
          {loading ? (
            <div className="space-y-3">
              {[...Array(6)].map((_, i) => (
                <Skeleton key={i} className="h-16 w-full rounded-lg" />
              ))}
            </div>
          ) : filteredActions.length === 0 ? (
            <AppEmptyState
              icon={Zap}
              title="No recommendations found"
              description={
                searchQuery
                  ? "Try adjusting your search query."
                  : "No recommendations match this filter yet. Run a site scan to discover opportunities."
              }
            />
          ) : viewMode === "list" ? (
            /* ─── List view with pagination ─────────────── */
            <div className="space-y-2">
              {paginatedActions.map((action) => (
                <ActionRow key={action.id} action={action} onActionClick={onActionClick} />
              ))}
              {totalPages > 1 && (
                <div className="flex items-center justify-between border-t border-border pt-4 mt-4">
                  <p className="text-xs text-muted-foreground">
                    Showing <span className="font-data tabular-nums">{(safePage - 1) * PAGE_SIZE + 1}</span>–
                    <span className="font-data tabular-nums">{Math.min(safePage * PAGE_SIZE, filteredActions.length)}</span>{" "}
                    of <span className="font-data tabular-nums">{filteredActions.length}</span>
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
              )}
            </div>
          ) : (
            /* ─── Grouped view ─────────────────────────── */
            <div className="space-y-4">
              {groupedActions.map(([type, groupActions]) => {
                const proposedInGroup = groupActions.filter((a) => a.status === "PROPOSED").length
                const isGroupProcessing = processingGroup === type
                const isExpanded = expandedGroups.has(type)
                const PREVIEW_COUNT = 3
                const hasMore = groupActions.length > PREVIEW_COUNT
                const visibleActions = isExpanded ? groupActions : groupActions.slice(0, PREVIEW_COUNT)
                const hiddenCount = groupActions.length - PREVIEW_COUNT

                const toggleExpand = () => {
                  setExpandedGroups((prev) => {
                    const next = new Set(prev)
                    if (next.has(type)) {
                      next.delete(type)
                    } else {
                      next.add(type)
                    }
                    return next
                  })
                }

                return (
                  <div key={type} className="rounded-lg border border-border overflow-hidden">
                    {/* Group header */}
                    <div className="flex flex-wrap items-center justify-between gap-2 bg-muted/30 px-4 py-3">
                      <div className="flex items-center gap-3">
                        <Badge variant="outline" className="text-xs font-medium">
                          {formatActionType(type)}
                        </Badge>
                        <span className="text-sm text-muted-foreground">
                          <span className="font-data tabular-nums font-medium text-foreground">{groupActions.length}</span>{" "}
                          action{groupActions.length !== 1 ? "s" : ""}
                        </span>
                      </div>

                      {/* Batch buttons — only show if there are PROPOSED actions */}
                      {proposedInGroup > 0 && onBatchApprove && (
                        <div className="flex items-center gap-2">
                          <span className="text-xs text-muted-foreground">
                            {proposedInGroup} to review
                          </span>
                          <Button
                            variant="outline"
                            size="sm"
                            className="h-7 gap-1 text-xs text-green-700 border-green-200 hover:bg-green-50 dark:text-green-400 dark:border-green-800 dark:hover:bg-green-950"
                            disabled={isProcessing}
                            onClick={() => handleBatchApproveGroup(type)}
                          >
                            {isGroupProcessing && processingGroup === type ? (
                              <Loader2 className="h-3 w-3 animate-spin" />
                            ) : (
                              <CheckCircle2 className="h-3 w-3" />
                            )}
                            Approve all
                          </Button>
                          {onBatchReject && (
                            <Button
                              variant="outline"
                              size="sm"
                              className="h-7 gap-1 text-xs text-red-700 border-red-200 hover:bg-red-50 dark:text-red-400 dark:border-red-800 dark:hover:bg-red-950"
                              disabled={isProcessing}
                              onClick={() => handleBatchRejectGroup(type)}
                            >
                              <XCircle className="h-3 w-3" />
                              Reject all
                            </Button>
                          )}
                        </div>
                      )}
                    </div>

                    {/* Preview actions (max 3 by default) */}
                    <div className="divide-y divide-border">
                      {visibleActions.map((action) => (
                        <ActionRow key={action.id} action={action} onActionClick={onActionClick} compact />
                      ))}
                    </div>

                    {/* Expand / Collapse toggle */}
                    {hasMore && (
                      <button
                        onClick={toggleExpand}
                        className="flex w-full items-center justify-center gap-2 border-t border-border bg-muted/20 px-4 py-2.5 text-sm font-medium text-muted-foreground transition-colors hover:bg-muted/40 hover:text-foreground"
                      >
                        {isExpanded ? (
                          <>
                            <ChevronUp className="h-4 w-4" />
                            Show less
                          </>
                        ) : (
                          <>
                            <ChevronDown className="h-4 w-4" />
                            Show all {groupActions.length} ({hiddenCount} more)
                          </>
                        )}
                      </button>
                    )}
                  </div>
                )
              })}
            </div>
          )}
        </CardContent>
      </Card>
    </div>
  )
}

/* ─── Shared action row component ───────────────────────────────── */

function ActionRow({
  action,
  onActionClick,
  compact = false,
}: {
  action: Action
  onActionClick?: (action: Action) => void
  compact?: boolean
}) {
  return (
    <button
      onClick={() => onActionClick?.(action)}
      className={`flex w-full items-center gap-4 text-left transition-all hover:bg-muted/50 ${
        compact ? "px-4 py-3" : "rounded-lg border border-border p-4 hover:border-border/80"
      }`}
    >
      <div
        className={`flex h-10 w-10 shrink-0 items-center justify-center rounded-lg border font-data text-sm font-bold tabular-nums ${priorityColor(action.priority_score)}`}
      >
        {action.priority_score}
      </div>

      <div className="min-w-0 flex-1">
        <div className="mb-1 flex flex-wrap items-center gap-2">
          {!compact && (
            <Badge variant="outline" className="shrink-0 text-xs">
              {formatActionType(action.type)}
            </Badge>
          )}
          {action.source === "geo_analyzer" ? (
            <Badge variant="secondary" className="shrink-0 text-[10px] uppercase tracking-wide">
              GEO
            </Badge>
          ) : null}
          <StatusBadge status={action.status} className="shrink-0" />
        </div>
        <p className="truncate font-mono text-sm text-muted-foreground">{action.url.replace(/^https?:\/\//, "")}</p>
        {action.rationale ? <p className="mt-1 line-clamp-1 text-xs text-muted-foreground">{action.rationale}</p> : null}
      </div>

      <div className="hidden shrink-0 items-center gap-6 text-sm md:flex">
        <div className="text-right w-16">
          <p className="font-data font-semibold tabular-nums">{action.gsc_metrics?.clicks?.toLocaleString() || "--"}</p>
          <p className="text-[10px] uppercase text-muted-foreground">Clicks</p>
        </div>
        <div className="text-right w-16">
          <p className="font-data font-semibold tabular-nums">{action.gsc_metrics?.impressions?.toLocaleString() || "--"}</p>
          <p className="text-[10px] uppercase text-muted-foreground">Impr.</p>
        </div>
        <div className="text-right w-16">
          <p className="font-data font-semibold tabular-nums">{action.gsc_metrics?.position?.toFixed(1) || "--"}</p>
          <p className="text-[10px] uppercase text-muted-foreground">Pos.</p>
        </div>
      </div>
    </button>
  )
}
