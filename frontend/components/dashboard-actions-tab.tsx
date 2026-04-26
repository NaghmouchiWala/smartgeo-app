"use client"

import { useEffect, useMemo, useState } from "react"
import { Card, CardContent, CardDescription, CardHeader, CardTitle } from "@/components/ui/card"
import { Badge } from "@/components/ui/badge"
import { Input } from "@/components/ui/input"
import { Button } from "@/components/ui/button"
import { fetchJSON, type ApiResponse } from "@/lib/api-client"
import { formatActionType } from "@/lib/constants"
import type {
  DashboardAction,
  PrioritizedActionsResponse,
  PrioritizedActionSortField,
  PrioritizedActionScanScope,
} from "@/lib/action-types"
import { Skeleton } from "@/components/ui/skeleton"
import { Tabs, TabsList, TabsTrigger } from "@/components/ui/tabs"
import { Select, SelectContent, SelectItem, SelectTrigger, SelectValue } from "@/components/ui/select"
import { ArrowUpDown, Search, Zap, CheckCircle2, XCircle, LayoutGrid, List, Loader2, ChevronDown, ChevronUp, ChevronLeft, ChevronRight } from "lucide-react"
import { AppEmptyState } from "@/components/empty-state"
import { StatusBadge } from "@/components/ui/status-badge"
import { RecommendationConfidenceBadge, WritePolicyBadge } from "@/components/write-policy-badge"

type SortField = PrioritizedActionSortField
type ViewMode = "list" | "grouped"

const STATUS_TABS = [
  { value: "ALL", label: "All" },
  { value: "PROPOSED", label: "To Review" },
  { value: "APPROVED", label: "Approved" },
  { value: "REJECTED", label: "Rejected" },
  { value: "APPLIED", label: "Published" },
] as const

const PAGE_SIZE = 50
const GROUPED_VIEW_LIMIT = 2000
const API_PAGE_LIMIT = 100

type StatusFilter = (typeof STATUS_TABS)[number]["value"]

function priorityColor(score: number) {
  if (score >= 85) return "bg-red-500/15 text-red-700 border-red-200"
  if (score >= 65) return "bg-amber-500/15 text-amber-700 border-amber-200"
  return "bg-blue-500/10 text-blue-700 border-blue-200"
}

function PaginationControls({
  currentPage,
  safePage,
  totalPages,
  totalItems,
  onPageChange,
}: {
  currentPage: number
  safePage: number
  totalPages: number
  totalItems: number
  onPageChange: (page: number) => void
}) {
  if (totalPages <= 1) return null

  return (
    <div className="flex items-center justify-between border-t border-border pt-4 mt-4">
      <p className="text-xs text-muted-foreground">
        Showing <span className="font-data tabular-nums">{Math.min(totalItems, (safePage - 1) * PAGE_SIZE + 1)}</span>-
        <span className="font-data tabular-nums">{Math.min(safePage * PAGE_SIZE, totalItems)}</span>{" "}
        of <span className="font-data tabular-nums">{totalItems}</span>
      </p>
      <div className="flex gap-1">
        <Button
          variant="outline"
          size="sm"
          onClick={() => onPageChange(Math.max(1, currentPage - 1))}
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
                onClick={() => onPageChange(pageNumber)}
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
          onClick={() => onPageChange(Math.min(totalPages, currentPage + 1))}
          disabled={safePage >= totalPages}
        >
          <ChevronRight className="h-4 w-4" />
        </Button>
      </div>
    </div>
  )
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
  onActionClick?: (action: DashboardAction) => void
  refreshTrigger?: number
  onBatchApprove?: (actionIds: string[]) => Promise<void>
  onBatchReject?: (actionIds: string[]) => Promise<void>
  isProcessing?: boolean
}) {
  const [actions, setActions] = useState<DashboardAction[]>([])
  const [statusFilter, setStatusFilter] = useState<StatusFilter>("ALL")
  const [searchQuery, setSearchQuery] = useState("")
  const [debouncedSearchQuery, setDebouncedSearchQuery] = useState("")
  const [sortField, setSortField] = useState<SortField>("priority_score")
  const [sortAsc, setSortAsc] = useState(false)
  const [loading, setLoading] = useState(true)
  const [error, setError] = useState<string | null>(null)
  const [viewMode, setViewMode] = useState<ViewMode>("grouped")
  const [processingGroup, setProcessingGroup] = useState<string | null>(null)
  const [expandedGroups, setExpandedGroups] = useState<Set<string>>(new Set())
  const [statusCounts, setStatusCounts] = useState<Record<string, number>>({})
  const [totalFromServer, setTotalFromServer] = useState(0)
  const [currentPage, setCurrentPage] = useState(1)
  const [scanScope] = useState<PrioritizedActionScanScope>("latest_completed")
  const [latestCompletedJobId, setLatestCompletedJobId] = useState<string | null>(null)

  useEffect(() => {
    const timeout = window.setTimeout(() => {
      setDebouncedSearchQuery(searchQuery.trim())
    }, 300)
    return () => window.clearTimeout(timeout)
  }, [searchQuery])

  useEffect(() => {
    setCurrentPage(1)
  }, [statusFilter, debouncedSearchQuery, sortField, sortAsc, viewMode])

  useEffect(() => {
    const loadActions = async () => {
      try {
        setLoading(true)
        setError(null)
        const serverStatus = statusFilter === "ALL" ? "ALL" : statusFilter
        const requestParams = {
          status: serverStatus,
          search: debouncedSearchQuery,
          sort_by: sortField,
          sort_dir: sortAsc ? "asc" : "desc",
          scan_scope: scanScope,
        }
        const fetchPage = async (limit: number, offset: number) =>
          fetchJSON<PrioritizedActionsResponse>(`/projects/${projectId}/actions/prioritized`, {
            ...requestParams,
            limit,
            offset,
          })

        let res: ApiResponse<PrioritizedActionsResponse>
        if (viewMode === "grouped") {
          const combinedItems: DashboardAction[] = []
          let offset = 0
          let total = 0
          let firstResponse: PrioritizedActionsResponse | null = null

          do {
            const pageRes = await fetchPage(API_PAGE_LIMIT, offset)
            if (pageRes.error) {
              throw new Error(pageRes.error)
            }
            const pageData = pageRes.data
            if (!firstResponse) {
              firstResponse = pageData ?? null
              total = pageData?.total ?? pageData?.items?.length ?? 0
            }
            const pageItems = pageData?.items || []
            combinedItems.push(...pageItems)
            offset += pageItems.length
            if (pageItems.length < API_PAGE_LIMIT) {
              break
            }
          } while (offset < total && offset < GROUPED_VIEW_LIMIT)

          res = {
            data: {
              ...(firstResponse ?? {}),
              items: combinedItems,
              total,
            },
            error: null,
            status: 200,
          }
        } else {
          res = await fetchPage(PAGE_SIZE, (currentPage - 1) * PAGE_SIZE)
        }

        if (res.error) {
          throw new Error(res.error)
        }
        setActions(res.data?.items || [])
        setTotalFromServer(res.data?.total ?? res.data?.items?.length ?? 0)
        setLatestCompletedJobId(res.data?.listing_context?.latest_completed_job_id ?? null)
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

    void loadActions()
  }, [projectId, statusFilter, refreshTrigger, currentPage, debouncedSearchQuery, sortField, sortAsc, scanScope, viewMode])

  const activeStatusLabel = useMemo(
    () => STATUS_TABS.find((tab) => tab.value === statusFilter)?.label ?? statusFilter,
    [statusFilter],
  )

  const filteredActions = actions
  const totalPages = Math.ceil(Math.max(totalFromServer, 0) / PAGE_SIZE)
  const safePage = Math.min(Math.max(currentPage, 1), Math.max(totalPages, 1))
  const paginatedActions = filteredActions

  useEffect(() => {
    if (currentPage !== safePage) {
      setCurrentPage(safePage)
    }
  }, [currentPage, safePage])

  // Group actions by type for the grouped view
  const groupedActions = useMemo(() => {
    const groups = new Map<string, DashboardAction[]>()
    for (const action of filteredActions) {
      const type = action.type
      const existing = groups.get(type)
      if (existing) {
        existing.push(action)
      } else {
        groups.set(type, [action])
      }
    }
    // Preserve server ordering so grouped mode respects the active backend sort.
    return Array.from(groups.entries())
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

      {statusFilter === "APPROVED" ? (
        <div className="rounded-lg border border-blue-200 bg-blue-50/40 px-4 py-3 text-xs text-muted-foreground">
          Approved actions can still include items that are already scheduled or running. Use
          {" "}
          <span className="font-medium text-foreground">Publish</span>
          {" "}
          for one-click-ready execution state.
        </div>
      ) : null}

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
            {scanScope === "latest_completed" && latestCompletedJobId ? (
              <> &middot; latest scan {latestCompletedJobId.slice(0, 8)}</>
            ) : null}
            {viewMode === "grouped" ? <> &middot; grouped across filtered results</> : null}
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
              <PaginationControls
                currentPage={currentPage}
                safePage={safePage}
                totalPages={totalPages}
                totalItems={totalFromServer}
                onPageChange={setCurrentPage}
              />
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

                      <div className="flex items-center gap-2">
                        {proposedInGroup > 0 && onBatchApprove ? (
                          <>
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
                          </>
                        ) : (
                          <span className="rounded-full border border-border/70 bg-background/80 px-2.5 py-1 text-[11px] font-medium uppercase tracking-wide text-muted-foreground">
                            No items pending review
                          </span>
                        )}
                      </div>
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
  action: DashboardAction
  onActionClick?: (action: DashboardAction) => void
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
          <RecommendationConfidenceBadge confidence={action.recommendation_confidence} />
          {action.write_policy?.mode ? <WritePolicyBadge mode={action.write_policy.mode} /> : null}
          {action.page_type ? (
            <Badge variant="outline" className="shrink-0 text-[10px] uppercase tracking-wide">
              {action.page_type}
            </Badge>
          ) : null}
          {action.needs_reaudit ? (
            <Badge variant="secondary" className="shrink-0 text-[10px] uppercase tracking-wide border-amber-200 bg-amber-50 text-amber-700 dark:bg-amber-950/30 dark:text-amber-300">
              Re-audit
            </Badge>
          ) : null}
        </div>
        <p className="truncate font-mono text-sm text-muted-foreground">{action.url.replace(/^https?:\/\//, "")}</p>
        {(action.problem_summary || action.rationale) ? <p className="mt-1 line-clamp-1 text-xs text-muted-foreground">{action.problem_summary || action.rationale}</p> : null}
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
