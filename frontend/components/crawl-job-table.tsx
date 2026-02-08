"use client"

import { Fragment } from "react"
import { Card, CardContent, CardDescription, CardHeader, CardTitle } from "@/components/ui/card"
import { Badge } from "@/components/ui/badge"
import { Button } from "@/components/ui/button"
import { Skeleton } from "@/components/ui/skeleton"
import { Progress } from "@/components/ui/progress"
import { Eye, Radar } from "lucide-react"
import type { CrawlJob, JobStatus } from "@/lib/crawl-types"

interface CrawlJobTableProps {
  jobs: CrawlJob[]
  loading: boolean
  onViewJob: (job: CrawlJob) => void
  onStartScanClick: () => void
}

function StatusBadge({ status }: { status: JobStatus }) {
  const map: Record<JobStatus, { variant: "default" | "secondary" | "destructive" | "outline"; className: string }> = {
    QUEUED: { variant: "secondary", className: "" },
    RUNNING: { variant: "outline", className: "border-blue-500/40 text-blue-600 bg-blue-500/10" },
    DONE: { variant: "outline", className: "border-green-500/40 text-green-600 bg-green-500/10" },
    FAILED: { variant: "destructive", className: "" },
    CANCELLED: { variant: "outline", className: "border-amber-500/40 text-amber-600 bg-amber-500/10" },
  }

  const cfg = map[status] ?? map.QUEUED

  return (
    <Badge variant={cfg.variant} className={`text-xs gap-1 ${cfg.className}`}>
      {status === "RUNNING" && (
        <span className="relative flex h-2 w-2">
          <span className="animate-ping absolute inline-flex h-full w-full rounded-full bg-blue-400 opacity-75" />
          <span className="relative inline-flex rounded-full h-2 w-2 bg-blue-500" />
        </span>
      )}
      {status}
    </Badge>
  )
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
          <div className="py-12 text-center">
            <Radar className="h-10 w-10 text-muted-foreground mx-auto mb-3" />
            <p className="text-sm text-muted-foreground mb-4">No crawl jobs yet</p>
            <Button onClick={onStartScanClick} size="sm">
              Start your first scan
            </Button>
          </div>
        ) : (
          <div className="overflow-x-auto">
            <table className="w-full text-sm">
              <thead>
                <tr className="border-b border-border text-muted-foreground text-xs font-medium uppercase">
                  <th className="text-left py-3 px-2">Job ID</th>
                  <th className="text-left py-3 px-2">Status</th>
                  <th className="text-left py-3 px-2">Strategy</th>
                  <th className="text-left py-3 px-2">Created</th>
                  <th className="text-left py-3 px-2">Started</th>
                  <th className="text-left py-3 px-2">Finished</th>
                  <th className="text-center py-3 px-2">Fetched</th>
                  <th className="text-center py-3 px-2">Failed</th>
                  <th className="text-center py-3 px-2">Actions</th>
                  <th className="text-right py-3 px-2"></th>
                </tr>
              </thead>
              <tbody>
                {jobs.map((job) => {
                  const fetched = job.stats.fetched_ok ?? 0
                  const maxUrls = job.config.max_urls_total
                  const hasProgress = job.status === "RUNNING" && maxUrls && maxUrls > 0
                  const progressPercent = hasProgress ? Math.min((fetched / maxUrls) * 100, 100) : 0
                  
                  return (
                    <Fragment key={job.id}>
                      <tr
                        className="border-b border-border hover:bg-muted/50 cursor-pointer transition-colors"
                        onClick={() => onViewJob(job)}
                      >
                        <td className="py-3 px-2 font-mono text-xs text-muted-foreground">
                          {shortId(job.id)}
                        </td>
                        <td className="py-3 px-2">
                          <StatusBadge status={job.status} />
                        </td>
                        <td className="py-3 px-2">
                          <Badge variant="outline" className="text-xs">
                            {job.strategy}
                          </Badge>
                        </td>
                        <td className="py-3 px-2 text-xs text-muted-foreground">{fmtDate(job.created_at)}</td>
                        <td className="py-3 px-2 text-xs text-muted-foreground">{fmtDate(job.started_at)}</td>
                        <td className="py-3 px-2 text-xs text-muted-foreground">{fmtDate(job.finished_at)}</td>
                        <td className="py-3 px-2 text-center font-semibold">{fetched}</td>
                        <td className="py-3 px-2 text-center font-semibold">{job.stats.failed ?? 0}</td>
                        <td className="py-3 px-2 text-center font-semibold">{job.stats.actions_created ?? 0}</td>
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
                              <span className="text-xs text-muted-foreground whitespace-nowrap">
                                {fetched.toLocaleString()} / {maxUrls.toLocaleString()} URLs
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
