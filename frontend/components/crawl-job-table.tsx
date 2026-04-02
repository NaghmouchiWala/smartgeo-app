"use client"

import { Fragment } from "react"
import { Card, CardContent, CardDescription, CardHeader, CardTitle } from "@/components/ui/card"
import { Badge } from "@/components/ui/badge"
import { Button } from "@/components/ui/button"
import { Skeleton } from "@/components/ui/skeleton"
import { Progress } from "@/components/ui/progress"
import { Eye, Radar } from "lucide-react"
import type { CrawlJob } from "@/lib/crawl-types"
import { StatusBadge } from "@/components/ui/status-badge"
import { AppEmptyState } from "@/components/empty-state"

interface CrawlJobTableProps {
  jobs: CrawlJob[]
  loading: boolean
  onViewJob: (job: CrawlJob) => void
  onStartScanClick: () => void
}

function shortId(id: string) {
  return id.length > 8 ? id.slice(0, 8) : id
}

function fmtDate(d: string | null) {
  if (!d) return "\u2014"
  return new Date(d).toLocaleString(undefined, {
    month: "short",
    day: "numeric",
    hour: "2-digit",
    minute: "2-digit",
  })
}

export function CrawlJobTable({ jobs, loading, onViewJob, onStartScanClick }: CrawlJobTableProps) {
  return (
    <Card>
      <CardHeader>
        <CardTitle className="text-base font-semibold">Job Queue</CardTitle>
        <CardDescription>{jobs.length} crawl job{jobs.length !== 1 ? "s" : ""}</CardDescription>
      </CardHeader>
      <CardContent>
        {loading ? (
          <div className="space-y-2">
            {[...Array(3)].map((_, i) => (
              <Skeleton key={i} className="h-12 w-full" />
            ))}
          </div>
        ) : jobs.length === 0 ? (
          <AppEmptyState
            icon={Radar}
            title="No crawl jobs yet"
            description="Start a new scan to analyze your site structure and content."
            actionLabel="Start your first scan"
            onAction={onStartScanClick}
          />
        ) : (
          <div className="overflow-x-auto">
            <table className="w-full text-sm">
              <thead>
                <tr className="border-b border-border text-muted-foreground text-xs font-medium uppercase">
                  <th className="text-left py-3 px-2">Job ID</th>
                  <th className="text-center py-3 px-2">Status</th>
                  <th className="text-left py-3 px-2">Strategy</th>
                  <th className="text-left py-3 px-2">Created</th>
                  <th className="text-left py-3 px-2">Started</th>
                  <th className="text-left py-3 px-2">Finished</th>
                  <th className="text-right py-3 px-2">Fetched</th>
                  <th className="text-right py-3 px-2">Failed</th>
                  <th className="text-right py-3 px-2">Actions</th>
                  <th className="text-right py-3 px-2"></th>
                </tr>
              </thead>
              <tbody>
                {jobs.map((job) => {
                  const fetched = job.stats.fetched_ok ?? 0
                  const discovered = job.stats.discovered_total ?? 0
                  const maxUrls = job.config.max_urls_total
                  const isCancelling =
                    !!job.cancel_requested_at && (job.status === "RUNNING" || job.status === "QUEUED")
                  const displayStatus = isCancelling ? "CANCELLING" : job.status
                  const progressDenominator = discovered > 0 ? discovered : (maxUrls && maxUrls > 0 ? maxUrls : 0)
                  const hasProgress = (job.status === "RUNNING" || job.status === "QUEUED") && progressDenominator > 0
                  const progressPercent = hasProgress ? Math.min((fetched / progressDenominator) * 100, 100) : 0
                  
                  return (
                    <Fragment key={job.id}>
                      <tr
                        className="border-b border-border hover:bg-muted/50 cursor-pointer transition-colors"
                        onClick={() => onViewJob(job)}
                      >
                        <td className="py-3 px-2 font-mono text-xs text-muted-foreground">
                          {shortId(job.id)}
                        </td>
                        <td className="py-3 px-2 text-center">
                          <div className="flex flex-col items-center gap-1">
                            <StatusBadge status={displayStatus} showPing={!isCancelling} className="mx-auto" />
                            {isCancelling ? (
                              <span className="text-[10px] text-muted-foreground uppercase tracking-wide">
                                Cancel requested
                              </span>
                            ) : null}
                          </div>
                        </td>
                        <td className="py-3 px-2">
                          <Badge variant="outline" className="text-xs">
                            {job.strategy}
                          </Badge>
                        </td>
                        <td className="py-3 px-2 text-xs text-muted-foreground">{fmtDate(job.created_at)}</td>
                        <td className="py-3 px-2 text-xs text-muted-foreground">{fmtDate(job.started_at)}</td>
                        <td className="py-3 px-2 text-xs text-muted-foreground">{fmtDate(job.finished_at)}</td>
                        <td className="py-3 px-2 text-right font-semibold font-data tabular-nums">{fetched}</td>
                        <td className="py-3 px-2 text-right font-semibold font-data tabular-nums">{job.stats.failed ?? 0}</td>
                        <td className="py-3 px-2 text-right font-semibold font-data tabular-nums">{job.stats.actions_created ?? 0}</td>
                        <td className="py-3 px-2 text-right">
                          <Button
                            variant="ghost"
                            size="sm"
                            onClick={(e) => {
                              e.stopPropagation()
                              onViewJob(job)
                            }}
                          >
                            <Eye className="h-4 w-4" />
                            <span className="sr-only">View job</span>
                          </Button>
                        </td>
                      </tr>
                      
                      {/* Progress bar row for RUNNING jobs */}
                      {hasProgress && (
                        <tr className="border-b border-border">
                          <td colSpan={10} className="py-2 px-2">
                            <div className="flex items-center gap-3">
                              <Progress value={progressPercent} className="flex-1 h-2" />
                              <span className="text-xs text-muted-foreground whitespace-nowrap font-data tabular-nums">
                                {fetched.toLocaleString()} / {progressDenominator.toLocaleString()} URLs
                              </span>
                            </div>
                          </td>
                        </tr>
                      )}
                    </Fragment>
                  )
                })}
              </tbody>
            </table>
          </div>
        )}
      </CardContent>
    </Card>
  )
}

export { StatusBadge, shortId, fmtDate }
