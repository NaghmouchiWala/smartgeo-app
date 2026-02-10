"use client"

import { useEffect, useMemo, useState } from "react"
import { Card, CardContent, CardDescription, CardHeader, CardTitle } from "@/components/ui/card"
import { Badge } from "@/components/ui/badge"
import { Input } from "@/components/ui/input"
import { Button } from "@/components/ui/button"
import { fetchJSON } from "@/lib/api-client"
import { Skeleton } from "@/components/ui/skeleton"
import { Tabs, TabsList, TabsTrigger } from "@/components/ui/tabs"
import { Select, SelectContent, SelectItem, SelectTrigger, SelectValue } from "@/components/ui/select"
import { ArrowUpDown, Search, Zap } from "lucide-react"
import { AppEmptyState } from "@/components/empty-state"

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

type SortField = "priority_score" | "updated_at" | "clicks"

const ACTION_TYPE_LABELS: Record<string, string> = {
  UPDATE_TITLE: "Improve page title",
  UPDATE_META_DESCRIPTION: "Improve meta description",
  META_DESCRIPTION: "Improve meta description",
  SET_CANONICAL: "Fix canonical URL",
  ADD_H1: "Add missing H1",
  ADD_ALT_TEXT: "Add image alt text",
  SET_HTML_LANG: "Set page language",
}

const STATUS_TABS = [
  { value: "ALL", label: "All" },
  { value: "PROPOSED", label: "To Review" },
  { value: "APPROVED", label: "Ready" },
  { value: "REJECTED", label: "Rejected" },
  { value: "APPLIED", label: "Published" },
] as const

type StatusFilter = (typeof STATUS_TABS)[number]["value"]

function formatActionType(type: string): string {
  return ACTION_TYPE_LABELS[type] || type.replaceAll("_", " ").toLowerCase().replace(/^\w/, (m) => m.toUpperCase())
}

function statusBadgeVariant(
  status: string,
): "default" | "secondary" | "destructive" | "outline" | null | undefined {
  switch (status) {
    case "PROPOSED":
      return "secondary"
    case "APPROVED":
      return "default"
    case "APPLIED":
      return "outline"
    case "REJECTED":
      return "destructive"
    default:
      return "outline"
  }
}

function statusLabel(status: string): string {
  switch (status) {
    case "PROPOSED":
      return "TO REVIEW"
    case "APPROVED":
      return "READY"
    case "APPLIED":
      return "PUBLISHED"
    case "REJECTED":
      return "REJECTED"
    default:
      return status
  }
}

function priorityColor(score: number) {
  if (score >= 85) return "bg-red-500/15 text-red-700 border-red-200"
  if (score >= 65) return "bg-amber-500/15 text-amber-700 border-amber-200"
  return "bg-blue-500/10 text-blue-700 border-blue-200"
}

export function DashboardActionsTab({
  projectId,
  onActionClick,
  refreshTrigger = 0,
}: {
  projectId: string
  onActionClick?: (action: Action) => void
  refreshTrigger?: number
}) {
  const [actions, setActions] = useState<Action[]>([])
  const [statusFilter, setStatusFilter] = useState<StatusFilter>("ALL")
  const [searchQuery, setSearchQuery] = useState("")
  const [sortField, setSortField] = useState<SortField>("priority_score")
  const [sortAsc, setSortAsc] = useState(false)
  const [loading, setLoading] = useState(true)
  const [error, setError] = useState<string | null>(null)

  useEffect(() => {
    const loadActions = async () => {
      try {
        setLoading(true)
        setError(null)
        const scopedAllRes = await fetchJSON<ActionsResponse>(
          `/projects/${projectId}/actions/prioritized`,
          {
            status: "ALL",
            limit: 100,
            offset: 0,
          },
        )
        if (scopedAllRes.error) {
          throw new Error(scopedAllRes.error)
        }
        setActions(scopedAllRes.data?.items || [])
      } catch (err) {
        setError(err instanceof Error ? err.message : "Failed to load actions")
      } finally {
        setLoading(false)
      }
    }

    void loadActions()
  }, [projectId, refreshTrigger])

  const statusCounts = useMemo(() => {
    const counts: Record<string, number> = { ALL: actions.length }
    actions.forEach((action) => {
      counts[action.status] = (counts[action.status] || 0) + 1
    })
    return counts
  }, [actions])

  const activeStatusLabel = useMemo(
    () => STATUS_TABS.find((tab) => tab.value === statusFilter)?.label ?? statusFilter,
    [statusFilter],
  )

  const filteredActions = useMemo(() => {
    let filtered = [...actions]

    if (statusFilter !== "ALL") {
      filtered = filtered.filter((action) => action.status === statusFilter)
    }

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
  }, [actions, searchQuery, sortField, sortAsc, statusFilter])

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
        </div>
      </div>

      <Card>
        <CardHeader className="pb-3">
          <CardTitle className="text-base">Recommended Improvements</CardTitle>
          <CardDescription>
            {filteredActions.length} recommendation{filteredActions.length !== 1 ? "s" : ""}{" "}
            {statusFilter !== "ALL" ? `(${activeStatusLabel.toLowerCase()})` : ""}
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
          ) : (
            <div className="space-y-2">
              {filteredActions.map((action) => (
                <button
                  key={action.id}
                  onClick={() => onActionClick?.(action)}
                  className="flex w-full items-center gap-4 rounded-lg border border-border p-4 text-left transition-all hover:border-border/80 hover:bg-muted/50"
                >
                  <div
                    className={`flex h-10 w-10 shrink-0 items-center justify-center rounded-lg border text-sm font-bold ${priorityColor(action.priority_score)}`}
                  >
                    {action.priority_score}
                  </div>

                  <div className="min-w-0 flex-1">
                    <div className="mb-1 flex flex-wrap items-center gap-2">
                      <Badge variant="outline" className="shrink-0 text-xs">
                        {formatActionType(action.type)}
                      </Badge>
                      <Badge variant={statusBadgeVariant(action.status)} className="shrink-0 text-xs">
                        {statusLabel(action.status)}
                      </Badge>
                    </div>
                    <p className="truncate font-mono text-sm text-muted-foreground">{action.url.replace(/^https?:\/\//, "")}</p>
                    {action.rationale ? <p className="mt-1 line-clamp-1 text-xs text-muted-foreground">{action.rationale}</p> : null}
                  </div>

                  <div className="hidden shrink-0 items-center gap-6 text-sm md:flex">
                    <div className="text-center">
                      <p className="font-semibold">{action.gsc_metrics?.clicks?.toLocaleString() || "--"}</p>
                      <p className="text-[10px] uppercase text-muted-foreground">Clicks</p>
                    </div>
                    <div className="text-center">
                      <p className="font-semibold">{action.gsc_metrics?.impressions?.toLocaleString() || "--"}</p>
                      <p className="text-[10px] uppercase text-muted-foreground">Impr.</p>
                    </div>
                    <div className="text-center">
                      <p className="font-semibold">{action.gsc_metrics?.position?.toFixed(1) || "--"}</p>
                      <p className="text-[10px] uppercase text-muted-foreground">Pos.</p>
                    </div>
                  </div>
                </button>
              ))}
            </div>
          )}
        </CardContent>
      </Card>
    </div>
  )
}
