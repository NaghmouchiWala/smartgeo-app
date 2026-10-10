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
    <Card className="min-w-0">
      <CardHeader>
        <CardTitle className="text-base font-semibold">Job Queue</CardTitle>
        <CardDescription>{jobs.length} crawl job{jobs.length !== 1 ? "s" : ""}</CardDescription>
      </CardHeader>
      <CardContent className="min-w-0">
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
          <>
          <div className="space-y-3 md:hidden">
            {jobs.map((job) => {
              const handled = job.stats.fetched_ok ?? 0
              const discovered = job.stats.discovered_total ?? 0
              const maxUrls = job.config.max_urls_total
              const isCancelling =
                !!job.cancel_requested_at && (job.status === "RUNNING" || job.status === "QUEUED")
              const displayStatus = isCancelling ? "CANCELLING" : job.status
              const progressDenominator = discovered > 0 ? discovered : (maxUrls && maxUrls > 0 ? maxUrls : 0)
              const hasProgress = (job.status === "RUNNING" || job.status === "QUEUED") && progressDenominator > 0
              const progressPercent = hasProgress ? Math.min((handled / progressDenominator) * 100, 100) : 0

              return (
                <button
                  key={job.id}
                  type="button"
                  onClick={() => onViewJob(job)}
                  className="w-full rounded-lg border border-hair bg-[var(--s-sunken)] p-4 text-left transition-colors duration-[240ms] ease-[var(--e-out-quart)] hover:border-[var(--hair-2)] hover:bg-[var(--s-raised)]"
                >
                  <div className="flex items-start justify-between gap-3">
                    <div className="min-w-0">
                      <p className="font-data text-xs text-ink-3">{shortId(job.id)}</p>
                      <p className="mt-1 text-sm font-semibold text-foreground">
                        {job.strategy.replaceAll("_", " ")}
                      </p>
                    </div>
                    <div className="shrink-0 text-right">
                      <StatusBadge status={displayStatus} showPing={!isCancelling} />
                      {isCancelling ? (
                        <p className="mt-1 text-[10px] uppercase tracking-wide text-muted-foreground">
                          Cancel requested
                        </p>
                      ) : null}
                    </div>
                  </div>

                  <div className="mt-4 grid grid-cols-3 gap-2 text-sm">
                    <CrawlJobMobileStat label="Handled" value={handled} />
                    <CrawlJobMobileStat label="Failed" value={job.stats.failed ?? 0} />
                    <CrawlJobMobileStat label="Actions" value={job.stats.actions_created ?? 0} />
                  </div>

                  <div className="mt-4 grid gap-2 text-xs text-muted-foreground">
                    <div className="flex justify-between gap-3">
                      <span>Created</span>
                      <span className="text-right">{fmtDate(job.created_at)}</span>
                    </div>
                    <div className="flex justify-between gap-3">
                      <span>Finished</span>
                      <span className="text-right">{fmtDate(job.finished_at)}</span>
                    </div>
                  </div>

                  {hasProgress ? (
                    <div className="mt-4">
                      <Progress value={progressPercent} className="h-2" />
                      <p className="mt-2 font-data tabular text-xs text-muted-foreground">
                        {handled.toLocaleString()} / {progressDenominator.toLocaleString()} URLs handled
                      </p>
                    </div>
                  ) : null}
                </button>
              )
            })}
          </div>

          <div className="hidden max-w-full overflow-x-auto md:block">
            <table className="w-full text-sm">
              <thead>
                <tr className="th-label border-b border-hair-2">
                  <th className="text-left py-3 px-2">Job ID</th>
                  <th className="text-center py-3 px-2">Status</th>
                  <th className="text-left py-3 px-2">Strategy</th>
                  <th className="text-left py-3 px-2">Created</th>
                  <th className="text-left py-3 px-2">Started</th>
                  <th className="text-left py-3 px-2">Finished</th>
                  <th className="text-right py-3 px-2">Handled</th>
                  <th className="text-right py-3 px-2">Failed</th>
                  <th className="text-right py-3 px-2">Actions</th>
                  <th className="text-right py-3 px-2"></th>
                </tr>
              </thead>
              <tbody>
                {jobs.map((job) => {
                  const handled = job.stats.fetched_ok ?? 0
                  const discovered = job.stats.discovered_total ?? 0
                  const maxUrls = job.config.max_urls_total
                  const isCancelling =
                    !!job.cancel_requested_at && (job.status === "RUNNING" || job.status === "QUEUED")
                  const displayStatus = isCancelling ? "CANCELLING" : job.status
                  const progressDenominator = discovered > 0 ? discovered : (maxUrls && maxUrls > 0 ? maxUrls : 0)
                  const hasProgress = (job.status === "RUNNING" || job.status === "QUEUED") && progressDenominator > 0
                  const progressPercent = hasProgress ? Math.min((handled / progressDenominator) * 100, 100) : 0
                  
                  return (
                    <Fragment key={job.id}>
                      <tr
                        className="border-b border-hair cursor-pointer transition-colors duration-[240ms] ease-[var(--e-out-quart)] hover:bg-[rgb(var(--c-fg)/0.03)]"
                        onClick={() => onViewJob(job)}
                      >
                        <td className="py-3 px-2 font-data text-xs text-ink-3">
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
                        <td className="py-3 px-2 font-data tabular text-xs text-muted-foreground">{fmtDate(job.created_at)}</td>
                        <td className="py-3 px-2 font-data tabular text-xs text-muted-foreground">{fmtDate(job.started_at)}</td>
                        <td className="py-3 px-2 font-data tabular text-xs text-muted-foreground">{fmtDate(job.finished_at)}</td>
                        <td className="py-3 px-2 text-right font-data font-semibold tabular-nums text-ink-1">{handled}</td>
                        <td className="py-3 px-2 text-right font-data font-semibold tabular-nums text-ink-1">{job.stats.failed ?? 0}</td>
                        <td className="py-3 px-2 text-right font-data font-semibold tabular-nums text-ink-1">{job.stats.actions_created ?? 0}</td>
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
                        <tr className="border-b border-hair">
                          <td colSpan={10} className="py-2 px-2">
                            <div className="flex items-center gap-3">
                              <Progress value={progressPercent} className="flex-1 h-2" />
                              <span className="font-data text-xs text-muted-foreground whitespace-nowrap tabular-nums">
                                {handled.toLocaleString()} / {progressDenominator.toLocaleString()} URLs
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
          </>
        )}
      </CardContent>
    </Card>
  )
}

function CrawlJobMobileStat({ label, value }: { label: string; value: number }) {
  return (
    <div className="rounded-md border border-hair bg-fg-subtle px-3 py-2">
      <p className="text-[11px] text-muted-foreground">{label}</p>
      <p className="mt-1 font-data text-base font-semibold tabular-nums text-ink-1">{value}</p>
    </div>
  )
}

export { StatusBadge, shortId, fmtDate }
