"use client"

import { useState, useEffect, useCallback } from "react"
import { Button } from "@/components/ui/button"
import { Skeleton } from "@/components/ui/skeleton"
import { Tooltip, TooltipContent, TooltipProvider, TooltipTrigger } from "@/components/ui/tooltip"
import { ChevronLeft, ChevronRight, AlertCircle } from "lucide-react"
import { listJobErrors } from "@/lib/crawl-api"
import type { CrawlErrorItem } from "@/lib/crawl-types"
import { AppEmptyState } from "@/components/empty-state"
import { StatusBadge } from "@/components/ui/status-badge"

interface CrawlErrorsTabProps {
  projectId: string
  jobId: string
  refreshKey?: string
}

export function CrawlErrorsTab({ projectId, jobId, refreshKey }: CrawlErrorsTabProps) {
  const [items, setItems] = useState<CrawlErrorItem[]>([])
  const [loading, setLoading] = useState(true)
  const [limit] = useState(20)
  const [offset, setOffset] = useState(0)

  const fetchErrors = useCallback(async () => {
    setLoading(true)
    const res = await listJobErrors(projectId, jobId, limit, offset)
    if (res.data) {
      const data = res.data as unknown as { items?: CrawlErrorItem[] }
      setItems(data.items ?? (Array.isArray(res.data) ? (res.data as unknown as CrawlErrorItem[]) : []))
    } else {
      setItems([])
    }
    setLoading(false)
  }, [projectId, jobId, limit, offset])

  useEffect(() => {
    fetchErrors()
  }, [fetchErrors])

  useEffect(() => {
    void fetchErrors()
  }, [fetchErrors, refreshKey])

  if (loading) {
    return (
      <div className="space-y-2">
        {[...Array(4)].map((_, i) => (
          <Skeleton key={i} className="h-10 w-full" />
        ))}
      </div>
    )
  }

  if (items.length === 0) {
    return (
      <div className="py-8">
        <AppEmptyState
          icon={AlertCircle}
          title="No crawl errors"
          description="No errors found for this job."
        />
      </div>
    )
  }

  return (
    <div className="space-y-4">
      <div className="overflow-x-auto">
        <table className="w-full text-sm">
          <thead>
            <tr className="th-label border-b border-hair-2">
              <th className="text-left py-2 px-2">Page</th>
              <th className="text-center py-2 px-2">State</th>
              <th className="text-left py-2 px-2">Issue</th>
              <th className="text-left py-2 px-2">What it means</th>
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
                <td className="py-2 px-2 text-xs font-medium text-[var(--bad)]">{item.issue_label ?? "Crawl could not finish this page"}</td>
                <td className="py-2 px-2 max-w-50">
                  <TooltipProvider>
                    <Tooltip>
                      <TooltipTrigger asChild>
                        <span className="text-xs text-ink-2 truncate block">
                          {item.issue_detail ?? "\u2014"}
                        </span>
                      </TooltipTrigger>
                      <TooltipContent side="top" className="max-w-sm break-all text-xs">
                        {item.issue_detail ?? "No detail"}
                      </TooltipContent>
                    </Tooltip>
                  </TooltipProvider>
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
