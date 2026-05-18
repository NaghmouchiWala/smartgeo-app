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
  PrioritizedActionGroup,
  PrioritizedActionGroupsResponse,
  PrioritizedActionsResponse,
  PrioritizedActionSortField,
  PrioritizedActionScanScope,
  PrioritizedActionGroupBy,
} from "@/lib/action-types"
import { Skeleton } from "@/components/ui/skeleton"
import { Tabs, TabsList, TabsTrigger } from "@/components/ui/tabs"
import { Select, SelectContent, SelectItem, SelectTrigger, SelectValue } from "@/components/ui/select"
import {
  AlertDialog,
  AlertDialogAction,
  AlertDialogCancel,
  AlertDialogContent,
  AlertDialogDescription,
  AlertDialogFooter,
  AlertDialogHeader,
  AlertDialogTitle,
} from "@/components/ui/alert-dialog"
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
const GROUPED_ITEMS_PER_GROUP = 50
type GroupMode = Exclude<PrioritizedActionGroupBy, "type">
type BulkActionKind = "approve" | "reject"
type BulkConfirmState = { kind: BulkActionKind; group: PrioritizedActionGroup } | null
type DiagnosticCounterItem = { key: string; label?: string; count: number }
type ProductSchemaDiagnostic = {
  read_only?: boolean
  totals?: {
    actions?: number
    previews_with_jsonld?: number
    offer_ready?: number
    preview_only?: number
    publishable?: number
  }
  states?: DiagnosticCounterItem[]
  top_reasons?: DiagnosticCounterItem[]
  included_fields?: DiagnosticCounterItem[]
  excluded_fields?: DiagnosticCounterItem[]
}

type StatusFilter = (typeof STATUS_TABS)[number]["value"]

function automationLabel(value?: string) {
  if (value === "auto_publish_safe") return "Auto-safe"
  if (value === "needs_review") return "Needs review"
  if (value === "manual_only") return "Manual review"
  return null
}

function confidenceLabel(value?: string) {
  if (value === "AUTO_PUBLISH_ELIGIBLE") return "Autopilot eligible"
  if (value === "AUTO_DRAFT") return "Auto draft"
  if (value === "REVIEW_READY") return "Review ready"
  if (value === "DIAGNOSTIC") return "Diagnostic"
  return null
}

function confidenceColor(value?: string) {
  if (value === "AUTO_PUBLISH_ELIGIBLE") return "border-emerald-200 bg-emerald-50 text-emerald-700"
  if (value === "AUTO_DRAFT") return "border-blue-200 bg-blue-50 text-blue-700"
  if (value === "DIAGNOSTIC") return "border-slate-200 bg-slate-50 text-slate-700"
  return "border-amber-200 bg-amber-50 text-amber-700"
}

function groupModeLabel(value: GroupMode) {
  return value === "template" ? "template" : "business outcome"
}

function isTechnicalCustomerLabel(value?: string | null) {
  const label = (value || "").trim()
  if (!label) return true
  if (/[ÂÃ�]/.test(label)) return true
  if (/https?:\/\//i.test(label) || /www\./i.test(label)) return true
  if (label.includes("{slug}") || label.includes("__") || label.includes("*/*")) return true
  if (/\/[^ ]/.test(label) && !/ pages \/ [^/]+$/i.test(label)) return true
  return label.split(/\s+/).some((part) => part.length > 44 || part.split("-").length > 5)
}

function fallbackGroupLabel(group: PrioritizedActionGroup) {
  const actionType = group.type.split("::").pop() || ""
  const actionLabel = actionType ? formatActionType(actionType) : "Recommendation"
  const firstItem = group.items?.[0]
  const pageType = (firstItem?.page_type || "").toString().toLowerCase()
  const pageLabel =
    pageType === "product"
      ? "Product pages"
      : pageType === "category"
        ? "Category pages"
        : pageType === "guide"
          ? "Guide pages"
          : pageType === "article"
            ? "Article pages"
            : pageType === "landing"
              ? "Landing pages"
              : "Similar pages"
  return `${pageLabel} - ${actionLabel}`
}

function groupDisplayLabel(group: PrioritizedActionGroup) {
  if (group.group_by !== "template") {
    return isTechnicalCustomerLabel(group.group_label) ? formatActionType(group.type) : group.group_label || formatActionType(group.type)
  }
  const actionType = group.type.split("::").pop() || ""
  const templateLabel = group.group_label || group.type.split("::", 1)[0]
  if (isTechnicalCustomerLabel(templateLabel)) {
    return fallbackGroupLabel(group)
  }
  return actionType ? `${formatActionType(actionType)} - ${templateLabel}` : templateLabel
}

function riskColor(value?: string) {
  if (value === "high") return "border-red-200 bg-red-50 text-red-700"
  if (value === "medium") return "border-amber-200 bg-amber-50 text-amber-700"
  return "border-emerald-200 bg-emerald-50 text-emerald-700"
}

function priorityColor(score: number) {
  if (score >= 85) return "bg-red-500/15 text-red-700 border-red-200"
  if (score >= 65) return "bg-amber-500/15 text-amber-700 border-amber-200"
  return "bg-blue-500/10 text-blue-700 border-blue-200"
}

function reviewableActionIds(group: PrioritizedActionGroup) {
  return group.reviewable_action_ids ?? group.proposed_action_ids
}

function reviewableCount(group: PrioritizedActionGroup) {
  return group.reviewable_count ?? reviewableActionIds(group).length
}

function manualOnlyCount(group: PrioritizedActionGroup) {
  return Math.max((group.proposed_count || 0) - reviewableCount(group), 0)
}

function reviewableActionTypeEntries(group: PrioritizedActionGroup) {
  return Object.entries(group.reviewable_action_type_counts || {})
    .filter(([, count]) => count > 0)
    .sort((a, b) => b[1] - a[1])
}

function displayActionTypeEntries(group: PrioritizedActionGroup) {
  const entries = Object.entries(group.action_type_counts || {})
    .filter(([, count]) => count > 0)
    .sort((a, b) => b[1] - a[1])
  if (entries.length > 0) return entries

  const itemCounts = new Map<string, number>()
  for (const item of group.items || []) {
    itemCounts.set(item.type, (itemCounts.get(item.type) || 0) + 1)
  }
  if (itemCounts.size > 0) {
    return Array.from(itemCounts.entries()).sort((a, b) => b[1] - a[1])
  }

  const fallbackType = group.type.split("::").pop() || group.type
  return fallbackType ? ([[fallbackType, group.total || 0]] as Array<[string, number]>) : []
}

function actionTypeCountLabel(entries: Array<[string, number]>) {
  return entries
    .slice(0, 3)
    .map(([type, count]) => `${count} ${formatActionType(type)}`)
    .join(" - ")
}

function bulkIds(group: PrioritizedActionGroup) {
  return reviewableActionIds(group)
}

function bulkReviewableTypeEntries(group: PrioritizedActionGroup) {
  const entries = reviewableActionTypeEntries(group)
  if (entries.length > 0) return entries
  const fallbackType = group.type.split("::").pop() || group.type
  return fallbackType ? ([[fallbackType, bulkIds(group).length]] as Array<[string, number]>) : []
}

function canBulkReviewGroup(group: PrioritizedActionGroup) {
  const entries = bulkReviewableTypeEntries(group)
  return bulkIds(group).length > 0 && entries.length === 1 && !group.proposed_action_ids_truncated
}

function groupHasActionType(group: PrioritizedActionGroup, actionType: string) {
  return displayActionTypeEntries(group).some(([type]) => type === actionType) || (group.items || []).some((item) => item.type === actionType)
}

function isProductSchemaReviewGroup(group: PrioritizedActionGroup) {
  return groupHasActionType(group, "PRODUCT_SCHEMA_QUALITY")
}

function manualReviewGroupSummary(group: PrioritizedActionGroup, manualOnlyInGroup: number) {
  if (isProductSchemaReviewGroup(group)) {
    return {
      label: "Review-only batch",
      title: "Product schema previews are ready to check",
      detail:
        "Review the verified fields and excluded fields before any future schema publishing flow. Nothing is published from this batch.",
      tone: "border-amber-200 bg-amber-50 text-amber-800",
    }
  }

  return {
    label: "Manual review needed",
    title: `${manualOnlyInGroup} item${manualOnlyInGroup !== 1 ? "s" : ""} need manual review`,
    detail: "These recommendations need individual review before any status change.",
    tone: "border-slate-200 bg-slate-50 text-slate-700",
  }
}

function counterValue(items: DiagnosticCounterItem[] | undefined, key: string) {
  return items?.find((item) => item.key === key)?.count ?? 0
}

function ProductSchemaReviewPanel({
  diagnostic,
  focused,
  onFocus,
  onClearFocus,
}: {
  diagnostic: ProductSchemaDiagnostic
  focused: boolean
  onFocus: () => void
  onClearFocus: () => void
}) {
  const totals = diagnostic.totals || {}
  const actionCount = totals.actions ?? 0
  if (actionCount <= 0) return null

  const readyCount = counterValue(diagnostic.states, "ready_for_schema_review")
  const needsDataCount = counterValue(diagnostic.states, "needs_verified_product_data")
  const topIncluded = (diagnostic.included_fields || []).slice(0, 4)
  const topExcluded = (diagnostic.excluded_fields || []).slice(0, 4)

  return (
    <div className="rounded-lg border border-amber-200 bg-amber-50/40 p-4">
      <div className="flex flex-col gap-4 lg:flex-row lg:items-start lg:justify-between">
        <div className="space-y-2">
          <div className="flex flex-wrap items-center gap-2">
            <h3 className="text-base font-semibold text-foreground">Product Schema review</h3>
            <Badge variant="outline" className="border-amber-200 bg-background text-amber-800">
              Read-only
            </Badge>
            <Badge variant="outline" className="border-slate-200 bg-background text-slate-700">
              Nothing published
            </Badge>
          </div>
          <p className="max-w-3xl text-sm text-muted-foreground">
            Product Schema previews are prepared from verified product facts. Review included and excluded fields here;
            publishing Product Schema remains disabled until a dedicated schema publishing flow exists.
          </p>
        </div>
        <Button variant={focused ? "secondary" : "outline"} size="sm" onClick={focused ? onClearFocus : onFocus}>
          {focused ? "Show all recommendations" : "Show Product Schema previews"}
        </Button>
      </div>

      <div className="mt-4 grid gap-3 md:grid-cols-4">
        <div className="rounded-md border border-amber-100 bg-background p-3">
          <p className="text-xs text-muted-foreground">Previews</p>
          <p className="mt-1 font-data text-2xl font-semibold tabular-nums">{actionCount.toLocaleString()}</p>
        </div>
        <div className="rounded-md border border-amber-100 bg-background p-3">
          <p className="text-xs text-muted-foreground">Ready to check</p>
          <p className="mt-1 font-data text-2xl font-semibold tabular-nums">{readyCount.toLocaleString()}</p>
        </div>
        <div className="rounded-md border border-amber-100 bg-background p-3">
          <p className="text-xs text-muted-foreground">Offer data included</p>
          <p className="mt-1 font-data text-2xl font-semibold tabular-nums">{(totals.offer_ready ?? 0).toLocaleString()}</p>
        </div>
        <div className="rounded-md border border-amber-100 bg-background p-3">
          <p className="text-xs text-muted-foreground">Needs more product data</p>
          <p className="mt-1 font-data text-2xl font-semibold tabular-nums">{needsDataCount.toLocaleString()}</p>
        </div>
      </div>

      <div className="mt-4 grid gap-3 lg:grid-cols-2">
        <div className="rounded-md border border-border bg-background p-3">
          <p className="text-xs font-medium uppercase text-muted-foreground">Most common included fields</p>
          <div className="mt-2 flex flex-wrap gap-1.5">
            {topIncluded.length > 0 ? (
              topIncluded.map((item) => (
                <Badge key={item.key} variant="outline" className="bg-emerald-50 text-emerald-700 border-emerald-200">
                  {item.key} - {item.count}
                </Badge>
              ))
            ) : (
              <span className="text-xs text-muted-foreground">No verified fields yet</span>
            )}
          </div>
        </div>
        <div className="rounded-md border border-border bg-background p-3">
          <p className="text-xs font-medium uppercase text-muted-foreground">Kept out until verified</p>
          <div className="mt-2 flex flex-wrap gap-1.5">
            {topExcluded.length > 0 ? (
              topExcluded.map((item) => (
                <Badge key={item.key} variant="outline" className="bg-slate-50 text-slate-700 border-slate-200">
                  {item.key} - {item.count}
                </Badge>
              ))
            ) : (
              <span className="text-xs text-muted-foreground">No excluded fields reported</span>
            )}
          </div>
        </div>
      </div>
    </div>
  )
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
  const [groupMode, setGroupMode] = useState<GroupMode>("business_outcome")
  const [processingGroup, setProcessingGroup] = useState<string | null>(null)
  const [bulkConfirm, setBulkConfirm] = useState<BulkConfirmState>(null)
  const [expandedGroups, setExpandedGroups] = useState<Set<string>>(new Set())
  const [statusCounts, setStatusCounts] = useState<Record<string, number>>({})
  const [totalFromServer, setTotalFromServer] = useState(0)
  const [currentPage, setCurrentPage] = useState(1)
  const [scanScope] = useState<PrioritizedActionScanScope>("latest_completed")
  const [latestCompletedJobId, setLatestCompletedJobId] = useState<string | null>(null)
  const [actionGroups, setActionGroups] = useState<PrioritizedActionGroup[]>([])
  const [schemaFocus, setSchemaFocus] = useState(false)
  const [schemaDiagnostic, setSchemaDiagnostic] = useState<ProductSchemaDiagnostic | null>(null)

  useEffect(() => {
    const timeout = window.setTimeout(() => {
      setDebouncedSearchQuery(searchQuery.trim())
    }, 300)
    return () => window.clearTimeout(timeout)
  }, [searchQuery])

  useEffect(() => {
    setCurrentPage(1)
  }, [statusFilter, debouncedSearchQuery, sortField, sortAsc, viewMode, groupMode, schemaFocus])

  useEffect(() => {
    let cancelled = false

    const loadSchemaDiagnostic = async () => {
      const res = await fetchJSON<ProductSchemaDiagnostic>(`/projects/${projectId}/observability/product-schema`)
      if (cancelled) return
      setSchemaDiagnostic(res.error ? null : res.data ?? null)
    }

    void loadSchemaDiagnostic()

    return () => {
      cancelled = true
    }
  }, [projectId, refreshTrigger])

  useEffect(() => {
    const loadActions = async () => {
      try {
        setLoading(true)
        setError(null)
        const serverStatus = statusFilter === "ALL" ? "ALL" : statusFilter
        const requestParams: Record<string, string | number | boolean> = {
          status: serverStatus,
          search: debouncedSearchQuery,
          sort_by: sortField,
          sort_dir: sortAsc ? "asc" : "desc",
          scan_scope: scanScope,
        }
        if (schemaFocus) {
          requestParams.action_type = "PRODUCT_SCHEMA_QUALITY"
        }
        const fetchPage = async (limit: number, offset: number) =>
          fetchJSON<PrioritizedActionsResponse>(`/projects/${projectId}/actions/prioritized`, {
            ...requestParams,
            limit,
            offset,
          })

        if (viewMode === "grouped") {
          const groupedRes = await fetchJSON<PrioritizedActionGroupsResponse>(`/projects/${projectId}/actions/prioritized/groups`, {
            ...requestParams,
            items_per_group: GROUPED_ITEMS_PER_GROUP,
            group_by: groupMode,
          })
          if (groupedRes.error) {
            throw new Error(groupedRes.error)
          }
          setActions([])
          setActionGroups(groupedRes.data?.groups || [])
          setTotalFromServer(groupedRes.data?.total ?? 0)
          setLatestCompletedJobId(groupedRes.data?.listing_context?.latest_completed_job_id ?? null)
          if (groupedRes.data?.status_counts) {
            setStatusCounts(groupedRes.data.status_counts)
          }
        } else {
          const res: ApiResponse<PrioritizedActionsResponse> = await fetchPage(PAGE_SIZE, (currentPage - 1) * PAGE_SIZE)
          if (res.error) {
            throw new Error(res.error)
          }
          setActions(res.data?.items || [])
          setActionGroups([])
          setTotalFromServer(res.data?.total ?? res.data?.items?.length ?? 0)
          setLatestCompletedJobId(res.data?.listing_context?.latest_completed_job_id ?? null)
          // Update counts from response if available
          if (res.data?.status_counts) {
            setStatusCounts(res.data.status_counts)
          }
        }
      } catch (err) {
        setError(err instanceof Error ? err.message : "Failed to load actions")
      } finally {
        setLoading(false)
      }
    }

    void loadActions()
  }, [projectId, statusFilter, refreshTrigger, currentPage, debouncedSearchQuery, sortField, sortAsc, scanScope, viewMode, groupMode, schemaFocus])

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

  const groupedActions = actionGroups
  const groupingLabel = groupModeLabel(groupMode)

  const requestBatchApproveGroup = (group: PrioritizedActionGroup) => {
    if (!onBatchApprove || !canBulkReviewGroup(group)) return
    setBulkConfirm({ kind: "approve", group })
  }

  const requestBatchRejectGroup = (group: PrioritizedActionGroup) => {
    if (!onBatchReject || !canBulkReviewGroup(group)) return
    setBulkConfirm({ kind: "reject", group })
  }

  const confirmBulkAction = async () => {
    if (!bulkConfirm) return
    const ids = bulkIds(bulkConfirm.group)
    if (ids.length === 0) return
    const handler = bulkConfirm.kind === "approve" ? onBatchApprove : onBatchReject
    if (!handler) return
    setProcessingGroup(bulkConfirm.group.type)
    try {
      await handler(ids)
      setBulkConfirm(null)
    } finally {
      setProcessingGroup(null)
    }
  }

  const proposedCount = useMemo(
    () => groupedActions.reduce((sum, group) => sum + reviewableActionIds(group).length, 0),
    [groupedActions],
  )

  const proposedCountIsLimited = useMemo(
    () => groupedActions.some((group) => group.proposed_action_ids_truncated),
    [groupedActions],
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

  const bulkConfirmGroup = bulkConfirm?.group
  const bulkConfirmIds = bulkConfirmGroup ? bulkIds(bulkConfirmGroup) : []
  const bulkConfirmTypes = bulkConfirmGroup ? bulkReviewableTypeEntries(bulkConfirmGroup) : []
  const bulkConfirmManualOnly = bulkConfirmGroup
    ? Math.max((bulkConfirmGroup.proposed_count || 0) - bulkConfirmIds.length, 0)
    : 0
  const bulkConfirmRisks = bulkConfirmGroup
    ? Array.from(new Set((bulkConfirmGroup.items || []).map((item) => item.risk_level).filter(Boolean))).slice(0, 3)
    : []

  return (
    <>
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
              <SelectItem value="business_value_score">Business value</SelectItem>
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
              title={`Group by ${groupingLabel}`}
            >
              <LayoutGrid className="h-4 w-4" />
            </Button>
          </div>
          {viewMode === "grouped" ? (
            <Select value={groupMode} onValueChange={(value) => setGroupMode(value as GroupMode)}>
              <SelectTrigger className="w-44">
                <SelectValue placeholder="Group by" />
              </SelectTrigger>
              <SelectContent>
                <SelectItem value="business_outcome">Outcome</SelectItem>
                <SelectItem value="template">Template</SelectItem>
              </SelectContent>
            </Select>
          ) : null}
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

      {schemaDiagnostic ? (
        <ProductSchemaReviewPanel
          diagnostic={schemaDiagnostic}
          focused={schemaFocus}
          onFocus={() => {
            setSchemaFocus(true)
            setViewMode("list")
            setStatusFilter("ALL")
            setSearchQuery("")
            setDebouncedSearchQuery("")
          }}
          onClearFocus={() => setSchemaFocus(false)}
        />
      ) : null}

      {/* Bulk-review safety banner */}
      {proposedCount > 0 && onBatchApprove && viewMode === "grouped" && (
        <div className="flex items-center justify-between rounded-lg border border-primary/20 bg-primary/5 px-4 py-3">
          <p className="text-sm text-foreground">
            <span className="font-data tabular-nums font-semibold">{proposedCount}</span>{" "}
            action{proposedCount !== 1 ? "s" : ""} ready for bulk review
            {proposedCountIsLimited ? " loaded for bulk review" : ""}
            <span className="text-muted-foreground"> - grouped batches keep one concrete fix type at a time</span>
          </p>
        </div>
      )}

      <Card>
        <CardHeader className="pb-3">
          <CardTitle className="text-base">Recommended Improvements</CardTitle>
          <CardDescription>
            <span className="font-data tabular-nums">{totalFromServer || filteredActions.length}</span>{" "}
            recommendation{(totalFromServer || filteredActions.length) !== 1 ? "s" : ""}{" "}
            {statusFilter !== "ALL" ? `(${activeStatusLabel.toLowerCase()})` : ""}
            {schemaFocus ? " - Product Schema only" : ""}
            {viewMode === "grouped" && groupedActions.length > 0 && (
              <> &middot; {groupedActions.length} {groupingLabel}{groupedActions.length !== 1 ? "s" : ""}</>
            )}
            {scanScope === "latest_completed" && latestCompletedJobId ? (
              <> &middot; latest scan {latestCompletedJobId.slice(0, 8)}</>
            ) : null}
            {viewMode === "grouped" ? (
              <> &middot; grouped by {groupingLabel}</>
            ) : null}
          </CardDescription>
        </CardHeader>
        <CardContent>
          {viewMode === "grouped" && groupedActions.some((group) => group.items_truncated) ? (
            <div className="mb-4 rounded-lg border border-blue-200 bg-blue-50/50 px-4 py-3 text-xs text-blue-900">
              Grouped view shows the top{" "}
              <span className="font-data tabular-nums">{GROUPED_ITEMS_PER_GROUP}</span>{" "}
              recommendations inside large groups. Switch to list view or refine filters to review every item.
            </div>
          ) : null}
          {loading ? (
            <div className="space-y-3">
              {[...Array(6)].map((_, i) => (
                <Skeleton key={i} className="h-16 w-full rounded-lg" />
              ))}
            </div>
          ) : (viewMode === "grouped" ? groupedActions.length === 0 : filteredActions.length === 0) ? (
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
            /* List view with pagination */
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
            /* Grouped view */
            <div className="space-y-4">
              {groupedActions.map((group) => {
                const type = group.type
                const groupActions = group.items
                const proposedInGroup = reviewableCount(group)
                const manualOnlyInGroup = manualOnlyCount(group)
                const reviewableTypes = bulkReviewableTypeEntries(group)
                const displayTypes = displayActionTypeEntries(group)
                const canApproveGroup = canBulkReviewGroup(group)
                const actionTypeSummary = actionTypeCountLabel(displayTypes)
                const manualReviewSummary =
                  proposedInGroup === 0 && manualOnlyInGroup > 0 ? manualReviewGroupSummary(group, manualOnlyInGroup) : null
                const isGroupProcessing = processingGroup === type
                const isExpanded = expandedGroups.has(type)
                const PREVIEW_COUNT = 3
                const hasMore = groupActions.length > PREVIEW_COUNT
                const visibleActions = isExpanded ? groupActions : groupActions.slice(0, PREVIEW_COUNT)
                const hiddenCount = Math.max(group.total - PREVIEW_COUNT, 0)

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
                            {groupDisplayLabel(group)}
                          </Badge>
                        {group.group_by === "template" ? (
                          <Badge variant="secondary" className="text-xs">
                            Template group
                          </Badge>
                        ) : null}
                        <span className="text-sm text-muted-foreground">
                          <span className="font-data tabular-nums font-medium text-foreground">{group.total}</span>{" "}
                          action{group.total !== 1 ? "s" : ""}
                        </span>
                        {actionTypeSummary ? (
                          <span className="text-xs text-muted-foreground">{actionTypeSummary}</span>
                        ) : null}
                      </div>

                      <div className="flex items-center gap-2">
                        {proposedInGroup > 0 && onBatchApprove ? (
                          <>
                            <span className="text-xs text-muted-foreground">
                              {proposedInGroup} to review
                              {manualOnlyInGroup > 0 ? ` - ${manualOnlyInGroup} require manual review` : ""}
                            </span>
                            <Button
                              variant="outline"
                              size="sm"
                              className="h-7 gap-1 text-xs text-green-700 border-green-200 hover:bg-green-50 dark:text-green-400 dark:border-green-800 dark:hover:bg-green-950"
                              disabled={isProcessing || !canApproveGroup}
                              onClick={() => requestBatchApproveGroup(group)}
                              title={
                                canApproveGroup
                                  ? undefined
                                  : group.proposed_action_ids_truncated
                                    ? "Refine the group before approving a large batch"
                                    : "Mixed action types must be reviewed separately"
                              }
                            >
                              {isGroupProcessing && processingGroup === type ? (
                                <Loader2 className="h-3 w-3 animate-spin" />
                              ) : (
                                <CheckCircle2 className="h-3 w-3" />
                              )}
                              {canApproveGroup ? `Approve ${formatActionType(reviewableTypes[0][0])}` : "Review by type"}
                            </Button>
                            {onBatchReject && (
                              <Button
                                variant="outline"
                                size="sm"
                                className="h-7 gap-1 text-xs text-red-700 border-red-200 hover:bg-red-50 dark:text-red-400 dark:border-red-800 dark:hover:bg-red-950"
                                disabled={isProcessing || !canApproveGroup}
                                onClick={() => requestBatchRejectGroup(group)}
                                title={
                                  canApproveGroup
                                    ? undefined
                                    : group.proposed_action_ids_truncated
                                      ? "Refine the group before rejecting a large batch"
                                      : "Mixed action types must be reviewed separately"
                                }
                              >
                                <XCircle className="h-3 w-3" />
                                Reject all
                              </Button>
                            )}
                          </>
                        ) : manualReviewSummary ? (
                          <div className="flex max-w-xl flex-wrap items-center justify-end gap-2 text-right">
                            <span
                              className={`rounded-full border px-2.5 py-1 text-[11px] font-semibold uppercase tracking-wide ${manualReviewSummary.tone}`}
                              title={manualReviewSummary.detail}
                            >
                              {manualReviewSummary.label}
                            </span>
                            <span className="text-xs text-muted-foreground">
                              {manualOnlyInGroup} item{manualOnlyInGroup !== 1 ? "s" : ""} - open rows to inspect
                            </span>
                          </div>
                        ) : (
                          <span className="rounded-full border border-border/70 bg-background/80 px-2.5 py-1 text-[11px] font-medium uppercase tracking-wide text-muted-foreground">
                            No items pending review
                          </span>
                        )}
                      </div>
                    </div>

                    {manualReviewSummary ? (
                      <div className="border-t border-border bg-amber-50/40 px-4 py-3 text-xs text-amber-900">
                        <p className="font-medium text-amber-950">{manualReviewSummary.title}</p>
                        <p className="mt-1 text-amber-800">{manualReviewSummary.detail}</p>
                      </div>
                    ) : null}

                    {/* Preview actions (max 3 by default) */}
                    <div className="divide-y divide-border">
                      {visibleActions.map((action) => (
                        <ActionRow key={action.id} action={action} onActionClick={onActionClick} compact />
                      ))}
                    </div>

                    {/* Expand / collapse toggle */}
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
                            {group.items_truncated ? (
                              <>Show top {groupActions.length} of {group.total} ({hiddenCount} more)</>
                            ) : (
                              <>Show all {group.total} ({hiddenCount} more)</>
                            )}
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
    <AlertDialog open={Boolean(bulkConfirm)} onOpenChange={(open) => !open && setBulkConfirm(null)}>
      <AlertDialogContent>
        <AlertDialogHeader>
          <AlertDialogTitle>
            {bulkConfirm?.kind === "reject" ? "Reject group actions?" : "Approve group actions?"}
          </AlertDialogTitle>
          <AlertDialogDescription>
            {bulkConfirmGroup ? (
              <span className="block space-y-2 text-sm">
                <span className="block">
                  This will {bulkConfirm?.kind} {bulkConfirmIds.length} reviewable action
                  {bulkConfirmIds.length !== 1 ? "s" : ""} in "{groupDisplayLabel(bulkConfirmGroup)}".
                </span>
                <span className="block">
                  Fix type: {actionTypeCountLabel(bulkConfirmTypes) || "not available"}.
                </span>
                <span className="block">
                  Risk: {bulkConfirmRisks.length > 0 ? bulkConfirmRisks.join(", ") : "not specified"}.
                </span>
                <span className="block">
                  Excluded: {bulkConfirmManualOnly} action
                  {bulkConfirmManualOnly !== 1 ? "s" : ""} that require manual review; items that are not ready or are not safe are not included.
                </span>
                <span className="block">
                  This only changes review status. Public publishing is still controlled by write policy and execution guards.
                </span>
              </span>
            ) : null}
          </AlertDialogDescription>
        </AlertDialogHeader>
        <AlertDialogFooter>
          <AlertDialogCancel>Cancel</AlertDialogCancel>
          <AlertDialogAction onClick={confirmBulkAction}>
            {bulkConfirm?.kind === "reject" ? "Reject reviewable actions" : "Approve reviewable actions"}
          </AlertDialogAction>
        </AlertDialogFooter>
      </AlertDialogContent>
    </AlertDialog>
    </>
  )
}

/* Shared action row component */

function ActionRow({
  action,
  onActionClick,
  compact = false,
}: {
  action: DashboardAction
  onActionClick?: (action: DashboardAction) => void
  compact?: boolean
}) {
  const business = action.business_context
  const businessScore = action.business_value_score ?? business?.impact?.score_0_100 ?? action.priority_score
  const automation = automationLabel(action.automation_level || business?.action_plan?.automation_level)
  const confidence = confidenceLabel(action.confidence_level)
  const risk = action.risk_level || business?.safety?.risk_level
  const kpi = business?.follow_up?.metric_to_monitor || business?.impact?.kpi
  const noSearchConsoleData = Boolean(business?.no_gsc_mode)
  const actionLabel = formatActionType(action.type)
  const specificSummary =
    action.value_summary && action.value_summary !== actionLabel ? action.value_summary : null
  const contextTitle = business?.title && business.title !== actionLabel ? business.title : null
  const supportingReason =
    specificSummary ||
    action.problem_summary ||
    action.rationale ||
    business?.user_problem ||
    business?.business_reason ||
    contextTitle
  const hasGscMetrics = Boolean(
    action.gsc_metrics?.clicks != null ||
      action.gsc_metrics?.impressions != null ||
      action.gsc_metrics?.position != null,
  )
  const searchConsoleMessage =
    action.search_console_message ||
    (action.search_console_status === "not_connected"
      ? "Connect Search Console to measure impact"
      : action.search_console_status === "connected_not_synced"
        ? "Waiting for Search Console sync"
        : action.search_console_status === "synced_no_page_data" || noSearchConsoleData
          ? "No Search Console data for this page yet"
          : null)

  return (
    <button
      onClick={() => onActionClick?.(action)}
      className={`flex w-full items-center gap-4 text-left transition-all hover:bg-muted/50 ${
        compact ? "px-4 py-3" : "rounded-lg border border-border p-4 hover:border-border/80"
      }`}
    >
      <div
        className={`flex h-10 w-10 shrink-0 items-center justify-center rounded-lg border font-data text-sm font-bold tabular-nums ${priorityColor(businessScore)}`}
      >
        {businessScore.toFixed(0)}
      </div>

      <div className="min-w-0 flex-1">
        <div className="mb-1 flex flex-wrap items-center gap-2">
          <Badge variant="outline" className="shrink-0 text-xs">
            {actionLabel}
          </Badge>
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
          {automation ? (
            <Badge variant="outline" className="shrink-0 text-[10px] uppercase tracking-wide">
              {automation}
            </Badge>
          ) : null}
          {confidence ? (
            <Badge
              variant="outline"
              className={`shrink-0 text-[10px] uppercase tracking-wide ${confidenceColor(action.confidence_level)}`}
              title={action.confidence_reason || undefined}
            >
              {confidence}
            </Badge>
          ) : null}
          {risk ? (
            <Badge variant="outline" className={`shrink-0 text-[10px] uppercase tracking-wide ${riskColor(risk)}`}>
              {risk} risk
            </Badge>
          ) : null}
        </div>
        <p className="mb-0.5 line-clamp-1 text-sm font-semibold text-foreground">{actionLabel}</p>
        <p className="truncate font-mono text-sm text-muted-foreground">{action.url.replace(/^https?:\/\//, "")}</p>
        {supportingReason ? (
          <p className="mt-1 line-clamp-1 text-xs text-muted-foreground">
            {supportingReason}
          </p>
        ) : null}
        <div className="mt-2 flex flex-wrap gap-2 text-[11px] text-muted-foreground">
          {hasGscMetrics ? (
            <span className="rounded-full bg-emerald-50 px-2 py-0.5 font-medium text-emerald-700">
              Search Console baseline available
            </span>
          ) : searchConsoleMessage ? (
            <span className="rounded-full bg-blue-50 px-2 py-0.5 font-medium text-blue-700">
              {searchConsoleMessage}
            </span>
          ) : null}
          {kpi ? (
            <span className="rounded-full bg-muted px-2 py-0.5">
              Tracked metric: {kpi}
            </span>
          ) : null}
        </div>
      </div>

      {hasGscMetrics ? (
        <div className="hidden shrink-0 items-center gap-6 text-sm md:flex">
          <div className="w-16 text-right">
            <p className="font-data font-semibold tabular-nums">{action.gsc_metrics?.clicks?.toLocaleString() || "--"}</p>
            <p className="text-[10px] uppercase text-muted-foreground">Clicks</p>
          </div>
          <div className="w-16 text-right">
            <p className="font-data font-semibold tabular-nums">{action.gsc_metrics?.impressions?.toLocaleString() || "--"}</p>
            <p className="text-[10px] uppercase text-muted-foreground">Impr.</p>
          </div>
          <div className="w-16 text-right">
            <p className="font-data font-semibold tabular-nums">{action.gsc_metrics?.position?.toFixed(1) || "--"}</p>
            <p className="text-[10px] uppercase text-muted-foreground">Pos.</p>
          </div>
        </div>
      ) : null}
    </button>
  )
}
