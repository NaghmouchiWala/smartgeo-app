"use client"

import { useState, useEffect, useCallback } from "react"
import { Button } from "@/components/ui/button"
import { Skeleton } from "@/components/ui/skeleton"
import { Select, SelectContent, SelectItem, SelectTrigger, SelectValue } from "@/components/ui/select"
import { Tooltip, TooltipContent, TooltipProvider, TooltipTrigger } from "@/components/ui/tooltip"
import { ChevronLeft, ChevronRight, Search } from "lucide-react"
import { listJobUrls } from "@/lib/crawl-api"
import type { CrawlUrlItem, UrlSourceFilter, UrlState } from "@/lib/crawl-types"
import { StatusBadge } from "@/components/ui/status-badge"
import { AppEmptyState } from "@/components/empty-state"

interface CrawlUrlsTabProps {
  projectId: string
  jobId: string
  refreshKey?: string
}

const URL_STATES: UrlState[] = [
  "PENDING",
  "FETCHING",
  "FETCHED",
  "EXTRACTED",
  "AUDITED",
  "ACTIONED",
  "FAILED",
  "SKIPPED",
]
const URL_STATE_LABELS: Record<UrlState, string> = {
  PENDING: "Waiting",
  FETCHING: "Loading",
  FETCHED: "Loaded",
  EXTRACTED: "Content read",
  AUDITED: "Audited",
  ACTIONED: "Review complete",
  FAILED: "Failed",
  SKIPPED: "Skipped",
}
const URL_SOURCE_OPTIONS: Array<{ value: UrlSourceFilter; label: string }> = [
  { value: "SITEMAP", label: "Contains sitemap" },
  { value: "CRAWL", label: "Contains crawl" },
  { value: "SITEMAP_ONLY", label: "Sitemap only" },
  { value: "CRAWL_ONLY", label: "Crawl only" },
  { value: "BOTH", label: "Both sources" },
]
const LIMIT_OPTIONS = [20, 50, 100]

export function CrawlUrlsTab({ projectId, jobId, refreshKey }: CrawlUrlsTabProps) {
  const [items, setItems] = useState<CrawlUrlItem[]>([])
  const [loading, setLoading] = useState(true)
  const [stateFilter, setStateFilter] = useState<string>("all")
  const [sourceFilter, setSourceFilter] = useState<string>("all")
  const [limit, setLimit] = useState(20)
  const [offset, setOffset] = useState(0)

  const fetchUrls = useCallback(async () => {
    setLoading(true)
    const res = await listJobUrls(projectId, jobId, {
      state: stateFilter === "all" ? null : stateFilter,
      source: sourceFilter === "all" ? null : sourceFilter,
      limit,
      offset,
    })
    if (res.data) {
      // The API returns { items, limit, offset } but items might be nested
      const data = res.data as unknown as { items?: CrawlUrlItem[] }
      setItems(data.items ?? (Array.isArray(res.data) ? (res.data as unknown as CrawlUrlItem[]) : []))
    } else {
      setItems([])
    }
    setLoading(false)
  }, [projectId, jobId, stateFilter, sourceFilter, limit, offset])

  useEffect(() => {
    fetchUrls()
  }, [fetchUrls])

  useEffect(() => {
    void fetchUrls()
  }, [fetchUrls, refreshKey])

  // Reset offset when filters change
  useEffect(() => {
    setOffset(0)
  }, [stateFilter, sourceFilter, limit])

  return (
    <div className="space-y-4">
      {/* Filters */}
      <div className="flex flex-wrap items-center gap-3">
        <Select value={stateFilter} onValueChange={setStateFilter}>
          <SelectTrigger className="w-36 h-8 text-xs">
            <SelectValue placeholder="State" />
          </SelectTrigger>
          <SelectContent>
            <SelectItem value="all">All States</SelectItem>
            {URL_STATES.map((s) => (
              <SelectItem key={s} value={s}>
                {URL_STATE_LABELS[s]}
              </SelectItem>
            ))}
          </SelectContent>
        </Select>

        <Select value={sourceFilter} onValueChange={setSourceFilter}>
          <SelectTrigger className="w-32 h-8 text-xs">
            <SelectValue placeholder="Source" />
          </SelectTrigger>
          <SelectContent>
            <SelectItem value="all">All Sources</SelectItem>
            {URL_SOURCE_OPTIONS.map((option) => (
              <SelectItem key={option.value} value={option.value}>
                {option.label}
              </SelectItem>
            ))}
          </SelectContent>
        </Select>

        <Select value={String(limit)} onValueChange={(v) => setLimit(Number(v))}>
          <SelectTrigger className="w-20 h-8 text-xs">
            <SelectValue />
          </SelectTrigger>
          <SelectContent>
            {LIMIT_OPTIONS.map((l) => (
              <SelectItem key={l} value={String(l)}>
                {l}
              </SelectItem>
            ))}
          </SelectContent>
        </Select>
      </div>

      {/* Table */}
      {loading ? (
        <div className="space-y-2">
          {[...Array(5)].map((_, i) => (
            <Skeleton key={i} className="h-10 w-full" />
          ))}
        </div>
      ) : items.length === 0 ? (
        <div className="py-8">
          <AppEmptyState
            icon={Search}
            title="No URLs found"
            description="No URLs match your current filters."
          />
        </div>
      ) : (
        <div className="overflow-x-auto">
          <table className="w-full text-sm">
            <thead>
              <tr className="th-label border-b border-hair-2">
                <th className="text-left py-2 px-2">Page</th>
                <th className="text-center py-2 px-2">State</th>
                <th className="text-left py-2 px-2">Crawl Note</th>
                <th className="text-left py-2 px-2">Sources</th>
                <th className="text-right py-2 px-2">Depth</th>
                <th className="text-right py-2 px-2">Tries</th>
                <th className="text-right py-2 px-2">Crawl Priority</th>
                <th className="text-right py-2 px-2">HTTP Status</th>
                <th className="text-left py-2 px-2">Content</th>
                <th className="text-left py-2 px-2">Updated</th>
              </tr>
            </thead>
            <tbody>
              {items.map((item, idx) => (
                <tr key={`${item.url_key}-${idx}`} className="border-b border-hair transition-colors duration-[240ms] ease-[var(--e-out-quart)] hover:bg-[rgb(var(--c-fg)/0.03)]">
                  <td className="py-2 px-2 max-w-50">
                    <TooltipProvider>
                      <Tooltip>
                        <TooltipTrigger asChild>
                          <span className="font-data text-xs text-ink-2 truncate block">
                            {item.url_normalized ?? item.url ?? item.url_key}
                          </span>
                        </TooltipTrigger>
                        <TooltipContent side="top" className="max-w-sm break-all text-xs">
                          {item.url}
                        </TooltipContent>
                      </Tooltip>
                    </TooltipProvider>
                  </td>
                  <td className="py-2 px-2 text-center">
                    <StatusBadge status={item.state} label={item.status_label} className="mx-auto" />
                  </td>
                  <td className="py-2 px-2 max-w-44">
                    <TooltipProvider>
                      <Tooltip>
                        <TooltipTrigger asChild>
                          <span className="text-xs text-ink-3 truncate block">
                            {item.issue_label ?? "\u2014"}
                          </span>
                        </TooltipTrigger>
                        <TooltipContent side="top" className="max-w-sm text-xs">
                          {item.issue_detail ?? item.issue_label ?? "No crawl note"}
                        </TooltipContent>
                      </Tooltip>
                    </TooltipProvider>
                  </td>
                  <td className="py-2 px-2 font-data text-xs text-ink-3">
                    {item.sources?.join(", ") ?? "\u2014"}
                  </td>
                  <td className="py-2 px-2 text-right font-data text-xs tabular-nums text-ink-2">{item.depth ?? "\u2014"}</td>
                  <td className="py-2 px-2 text-right font-data text-xs tabular-nums text-ink-2">{item.attempts ?? "\u2014"}</td>
                  <td className="py-2 px-2 text-right font-data text-xs tabular-nums text-ink-2">{item.priority ?? "\u2014"}</td>
                  <td className="py-2 px-2 text-right font-data text-xs tabular-nums text-ink-2">{item.http_status ?? "\u2014"}</td>
                  <td className="py-2 px-2 font-data text-xs text-ink-3 truncate max-w-25">
                    {item.content_type ?? "\u2014"}
                  </td>
                  <td className="py-2 px-2 font-data tabular text-xs text-muted-foreground">
                    {new Date(item.updated_at).toLocaleString(undefined, {
                      month: "short",
                      day: "numeric",
                      hour: "2-digit",
                      minute: "2-digit",
                    })}
                  </td>
                </tr>
              ))}
            </tbody>
          </table>
        </div>
      )}

      {/* Pagination */}
      <div className="flex items-center justify-between pt-2">
        <p className="font-data tabular text-xs text-muted-foreground">
          Showing {offset + 1}&ndash;{offset + items.length}
        </p>
        <div className="flex items-center gap-2">
          <Button
            variant="outline"
            size="sm"
            disabled={offset === 0}
            onClick={() => setOffset(Math.max(0, offset - limit))}
          >
            <ChevronLeft className="h-4 w-4" />
            <span className="sr-only">Previous page</span>
          </Button>
          <Button
            variant="outline"
            size="sm"
            disabled={items.length < limit}
            onClick={() => setOffset(offset + limit)}
          >
            <ChevronRight className="h-4 w-4" />
            <span className="sr-only">Next page</span>
          </Button>
        </div>
      </div>
    </div>
  )
}
