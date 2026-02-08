"use client"

import { useState, useEffect, useCallback } from "react"
import { Badge } from "@/components/ui/badge"
import { Button } from "@/components/ui/button"
import { Skeleton } from "@/components/ui/skeleton"
import { Select, SelectContent, SelectItem, SelectTrigger, SelectValue } from "@/components/ui/select"
import { Tooltip, TooltipContent, TooltipProvider, TooltipTrigger } from "@/components/ui/tooltip"
import { ChevronLeft, ChevronRight } from "lucide-react"
import { listJobUrls } from "@/lib/crawl-api"
import type { CrawlUrlItem, UrlState, UrlSource } from "@/lib/crawl-types"

interface CrawlUrlsTabProps {
  projectId: string
  jobId: string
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
const URL_SOURCES: UrlSource[] = ["SITEMAP", "CRAWL"]
const LIMIT_OPTIONS = [20, 50, 100]

function urlStateBadgeClass(s: string) {
  switch (s) {
    case "FETCHED":
    case "EXTRACTED":
    case "AUDITED":
    case "ACTIONED":
      return "border-green-500/40 text-green-600 bg-green-500/10"
    case "FAILED":
      return "border-red-500/40 text-red-600 bg-red-500/10"
    case "SKIPPED":
      return "border-amber-500/40 text-amber-600 bg-amber-500/10"
    case "FETCHING":
      return "border-blue-500/40 text-blue-600 bg-blue-500/10"
    default:
      return ""
  }
}

export function CrawlUrlsTab({ projectId, jobId }: CrawlUrlsTabProps) {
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
                {s}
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
            {URL_SOURCES.map((s) => (
              <SelectItem key={s} value={s}>
                {s}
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
        <p className="py-8 text-center text-sm text-muted-foreground">No URLs found for this filter.</p>
      ) : (
        <div className="overflow-x-auto">
          <table className="w-full text-sm">
            <thead>
              <tr className="border-b border-border text-muted-foreground text-xs font-medium uppercase">
                <th className="text-left py-2 px-2">URL Key</th>
                <th className="text-left py-2 px-2">State</th>
                <th className="text-left py-2 px-2">Sources</th>
                <th className="text-center py-2 px-2">Depth</th>
                <th className="text-center py-2 px-2">Attempts</th>
                <th className="text-center py-2 px-2">Priority</th>
                <th className="text-center py-2 px-2">HTTP</th>
                <th className="text-left py-2 px-2">Type</th>
                <th className="text-left py-2 px-2">Updated</th>
              </tr>
            </thead>
            <tbody>
              {items.map((item, idx) => (
                <tr key={`${item.url_key}-${idx}`} className="border-b border-border hover:bg-muted/50 transition-colors">
                  <td className="py-2 px-2 max-w-50">
                    <TooltipProvider>
                      <Tooltip>
                        <TooltipTrigger asChild>
                          <span className="font-mono text-xs text-muted-foreground truncate block">
                            {item.url_key}
                          </span>
                        </TooltipTrigger>
                        <TooltipContent side="top" className="max-w-sm break-all text-xs">
                          {item.url}
                        </TooltipContent>
                      </Tooltip>
                    </TooltipProvider>
                  </td>
                  <td className="py-2 px-2">
                    <Badge variant="outline" className={`text-xs ${urlStateBadgeClass(item.state)}`}>
                      {item.state}
                    </Badge>
                  </td>
                  <td className="py-2 px-2 text-xs text-muted-foreground">
                    {item.sources?.join(", ") ?? "\u2014"}
                  </td>
                  <td className="py-2 px-2 text-center text-xs">{item.depth ?? "\u2014"}</td>
                  <td className="py-2 px-2 text-center text-xs">{item.attempts ?? "\u2014"}</td>
                  <td className="py-2 px-2 text-center text-xs">{item.priority ?? "\u2014"}</td>
                  <td className="py-2 px-2 text-center text-xs">{item.http_status ?? "\u2014"}</td>
                  <td className="py-2 px-2 text-xs text-muted-foreground truncate max-w-25">
                    {item.content_type ?? "\u2014"}
                  </td>
                  <td className="py-2 px-2 text-xs text-muted-foreground">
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
        <p className="text-xs text-muted-foreground">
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
