"use client"

import { useState, useEffect, useRef, useCallback } from "react"
import { Card, CardContent, CardHeader, CardTitle } from "@/components/ui/card"
import { Button } from "@/components/ui/button"
import { Badge } from "@/components/ui/badge"
import { Switch } from "@/components/ui/switch"
import { Skeleton } from "@/components/ui/skeleton"
import { Alert, AlertDescription } from "@/components/ui/alert"
import {
  AlertDialog,
  AlertDialogAction,
  AlertDialogCancel,
  AlertDialogContent,
  AlertDialogDescription,
  AlertDialogFooter,
  AlertDialogHeader,
  AlertDialogTitle,
  AlertDialogTrigger,
} from "@/components/ui/alert-dialog"
import { Tabs, TabsContent, TabsList, TabsTrigger } from "@/components/ui/tabs"
import { X, RefreshCw, Ban, Loader2 } from "lucide-react"
import { getCrawlJob, cancelCrawlJob, getRenderCoverageReport } from "@/lib/crawl-api"
import { StatusBadge } from "@/components/ui/status-badge"
import { CrawlUrlsTab } from "@/components/crawl-urls-tab"
import { CrawlErrorsTab } from "@/components/crawl-errors-tab"
import type { CrawlJob, CrawlJobStats, CrawlJobConfig, RenderCoverageReport } from "@/lib/crawl-types"

interface CrawlJobDrawerProps {
  projectId: string
  jobId: string | null
  isOpen: boolean
  onClose: () => void
  onJobUpdated?: () => void
  onDataChanged?: () => void
  onToast?: (msg: string, variant?: "default" | "destructive") => void
}

function shortId(id: string) {
  return id.length > 8 ? id.slice(0, 8) : id
}

function statNumber(value: unknown): number {
  const parsed = Number(value ?? 0)
  return Number.isFinite(parsed) ? parsed : 0
}

// ── Stats KPI grid ───────────────────────────────────────────────

function hasRenderCoverageStats(stats: CrawlJobStats) {
  return (
    statNumber(stats.render_attempted) +
    statNumber(stats.render_required) +
    statNumber(stats.render_budget_exhausted) +
    statNumber(stats.render_priority_high) +
    statNumber(stats.render_priority_normal) +
    statNumber(stats.render_priority_low)
  ) > 0
}

const STAT_LABELS: { key: keyof CrawlJobStats; label: string }[] = [
  { key: "discovered_total", label: "URLs Found" },
  { key: "queued_total", label: "URLs Kept" },
  { key: "fetched_ok", label: "URLs Handled" },
  { key: "pages_loaded", label: "Pages Loaded" },
  { key: "failed", label: "Failed" },
  { key: "skipped", label: "Skipped" },
  { key: "extracted_done", label: "Pages Analyzed" },
  { key: "audits_done", label: "Pages Scored" },
  { key: "actions_created", label: "Actions Ready" },
  { key: "sitemap_discovered", label: "URLs in Sitemap" },
  { key: "crawl_discovered", label: "URLs Found on Site" },
  { key: "sitemap_queued", label: "Sitemap URLs Kept" },
  { key: "crawl_queued", label: "Crawl URLs Kept" },
  { key: "sitemap_audited", label: "Sitemap Pages Audited" },
  { key: "crawl_audited", label: "Crawl Pages Audited" },
  { key: "both_sources_audited", label: "Audited from Both" },
  { key: "sitemap_noise_rejected", label: "Low-Value Sitemap URLs" },
  { key: "unreliable_snapshots", label: "Pages Needing Better Evidence" },
  { key: "error_snapshots", label: "Error-Like Pages" },
  { key: "missing_from_sitemap_count", label: "Found Outside Sitemap" },
  { key: "not_crawlable_from_sitemap_count", label: "Blocked from Sitemap" },
  { key: "noise_ratio", label: "Low-Value URL Share" },
  { key: "consecutive_fail", label: "Failure Streak" },
  { key: "pending_collector_count", label: "Waiting on Collector" },
  { key: "collector_fetched", label: "Protected Pages Loaded" },
]

function StatsGrid({ stats }: { stats: CrawlJobStats }) {
  return (
    <div className="grid grid-cols-2 sm:grid-cols-3 gap-3">
      {STAT_LABELS.map(({ key, label }) => {
        const val = stats[key]
        const display =
          val === undefined || val === null
            ? "\u2014"
            : key === "noise_ratio"
              ? `${((val as number) * 100).toFixed(1)}%`
              : String(val)

        return (
          <Card key={key} className="shadow-none">
            <CardHeader className="p-3 pb-1">
              <CardTitle className="text-[10px] font-medium text-muted-foreground uppercase tracking-wide">
                {label}
              </CardTitle>
            </CardHeader>
            <CardContent className="p-3 pt-0">
              <p className="font-data tabular text-lg font-bold text-ink-1">{display}</p>
            </CardContent>
          </Card>
        )
      })}
    </div>
  )
}

function RenderCoverageSummary({ stats, report }: { stats: CrawlJobStats; report?: RenderCoverageReport | null }) {
  const attempted = statNumber(stats.render_attempted)
  const succeeded = statNumber(stats.render_succeeded)
  const stillNeedsRender = statNumber(stats.render_required)
  const capacityBusy = statNumber(stats.render_budget_exhausted)
  const highPriority = statNumber(stats.render_priority_high)
  const normalPriority = statNumber(stats.render_priority_normal)
  const lowPriority = statNumber(stats.render_priority_low)
  const hasRenderStats = hasRenderCoverageStats(stats)

  if (!hasRenderStats) {
    return null
  }

  const renderRate = attempted > 0 ? Math.round((succeeded / attempted) * 100) : 0
  const currentStillNeedsRender = report
    ? statNumber(report.by_priority.high.still_needs_browser) +
      statNumber(report.by_priority.normal.still_needs_browser) +
      statNumber(report.by_priority.low.still_needs_browser)
    : stillNeedsRender
  const currentCapacityBusy = report
    ? statNumber(report.by_priority.high.capacity_busy) +
      statNumber(report.by_priority.normal.capacity_busy) +
      statNumber(report.by_priority.low.capacity_busy)
    : capacityBusy
  const notLoadedForOtherReasons = report
    ? statNumber(report.by_priority.high.not_loaded_for_other_reasons) +
      statNumber(report.by_priority.normal.not_loaded_for_other_reasons) +
      statNumber(report.by_priority.low.not_loaded_for_other_reasons)
    : 0
  const recoveredCapacity = capacityBusy > 0 && currentCapacityBusy === 0

  return (
    <Card className="shadow-none border-[var(--info-line)] bg-[var(--info-bg)]">
      <CardHeader className="p-4 pb-2">
        <CardTitle className="text-sm font-semibold text-foreground">Browser render coverage</CardTitle>
        <p className="text-xs text-muted-foreground">
          Pages whose content appears after JavaScript runs are loaded in a browser before review.
        </p>
      </CardHeader>
      <CardContent className="p-4 pt-2 space-y-4">
        <div className="grid grid-cols-2 gap-3 sm:grid-cols-4">
          <RenderMetric label="Needed browser render" value={attempted} />
          <RenderMetric label="Rendered successfully" value={succeeded} helper={attempted ? `${renderRate}%` : undefined} />
          <RenderMetric label="Still waiting for browser render" value={currentStillNeedsRender} />
          <RenderMetric
            label="Currently blocked by browser capacity"
            value={currentCapacityBusy}
            helper={recoveredCapacity ? `${capacityBusy} recovered` : undefined}
          />
        </div>
        {notLoadedForOtherReasons > 0 || recoveredCapacity || report?.metadata.per_url_render_outcomes_complete === false ? (
          <div className="space-y-2 rounded-lg border border-[var(--info-line)] bg-[rgb(var(--c-card)/0.8)] p-3 text-xs text-ink-2">
            {recoveredCapacity ? (
              <p>Browser capacity was busy during retry, but no final URL remains blocked by capacity.</p>
            ) : null}
            {notLoadedForOtherReasons > 0 ? (
              <p>{notLoadedForOtherReasons} pages did not load for reasons outside browser rendering, such as HTTP errors or crawl rules.</p>
            ) : null}
            {report?.metadata.per_url_render_outcomes_complete === false ? (
              <p>This older crawl has incomplete per-URL render details. Run a new crawl for full priority-level QA.</p>
            ) : null}
          </div>
        ) : null}
        <div className="flex flex-wrap gap-2 text-xs">
          <span className="rounded-full border tone-info px-3 py-1">
            High priority: <strong>{highPriority}</strong>
          </span>
          <span className="rounded-full border tone-neutral px-3 py-1">
            Standard: <strong>{normalPriority}</strong>
          </span>
          <span className="rounded-full border tone-neutral px-3 py-1">
            Low priority: <strong>{lowPriority}</strong>
          </span>
        </div>
      </CardContent>
    </Card>
  )
}

function RenderMetric({ label, value, helper }: { label: string; value: number; helper?: string }) {
  return (
    <div className="rounded-lg border border-hair-2 bg-[rgb(var(--c-card)/0.8)] p-3">
      <p className="text-[10px] font-medium uppercase tracking-wide text-muted-foreground">{label}</p>
      <div className="mt-1 flex items-end gap-2">
        <p className="font-data tabular text-lg font-bold text-ink-1">{value}</p>
        {helper ? <p className="pb-0.5 text-xs text-muted-foreground">{helper}</p> : null}
      </div>
    </div>
  )
}

// ── Config section ───────────────────────────────────────────────

function ConfigSection({ config }: { config: CrawlJobConfig }) {
  const entries = Object.entries(config).filter(([, v]) => v !== undefined)

  return (
    <div className="space-y-2">
      {entries.map(([key, value]) => {
        let display: string
        if (typeof value === "boolean") {
          display = value ? "Yes" : "No"
        } else if (typeof value === "object" && value !== null) {
          if (key === "params_policy") {
            const pp = value as { allow_params?: string[]; pagination_max?: number }
            display = `allow: [${pp.allow_params?.join(", ")}] | max: ${pp.pagination_max}`
          } else {
            display = JSON.stringify(value)
          }
        } else {
          display = value === null ? "Auto" : String(value)
        }

        return (
          <div key={key} className="flex items-start justify-between gap-4 py-1.5 border-b border-hair last:border-b-0">
            <span className="text-xs font-medium text-muted-foreground uppercase tracking-wide min-w-35">
              {key.replace(/_/g, " ")}
            </span>
            <span className="font-data text-sm text-ink-2 text-right">{display}</span>
          </div>
        )
      })}
    </div>
  )
}

// ── Main Drawer ──────────────────────────────────────────────────

export function CrawlJobDrawer({
  projectId,
  jobId,
  isOpen,
  onClose,
  onJobUpdated,
  onDataChanged,
  onToast,
}: CrawlJobDrawerProps) {
  const [job, setJob] = useState<CrawlJob | null>(null)
  const [renderReport, setRenderReport] = useState<RenderCoverageReport | null>(null)
  const [loading, setLoading] = useState(false)
  const [cancelling, setCancelling] = useState(false)
  const [autoRefresh, setAutoRefresh] = useState(true)
  const [activeTab, setActiveTab] = useState("urls")
  const intervalRef = useRef<ReturnType<typeof setInterval> | null>(null)
  const inFlightRef = useRef(false)
  const lastRateLimitToastAtRef = useRef(0)
  const lastStatusRef = useRef<string | null>(null)
  const onToastRef = useRef(onToast)

  const isRunning = job?.status === "RUNNING" || job?.status === "QUEUED"
  const isCancelling = !!job?.cancel_requested_at && isRunning
  const displayStatus = isCancelling ? "CANCELLING" : job?.status ?? "NEUTRAL"

  useEffect(() => {
    onToastRef.current = onToast
  }, [onToast])

  const fetchJob = useCallback(async () => {
    if (!projectId || !jobId || inFlightRef.current) return
    inFlightRef.current = true
    const res = await getCrawlJob(projectId, jobId)
    if (res.data) {
      setJob(res.data)
      if (hasRenderCoverageStats(res.data.stats)) {
        const reportRes = await getRenderCoverageReport(projectId, jobId)
        setRenderReport(reportRes.data ?? null)
      } else {
        setRenderReport(null)
      }
      const nextStatus = res.data.status
      if (lastStatusRef.current !== nextStatus) {
        const previousStatus = lastStatusRef.current
        lastStatusRef.current = nextStatus
        onJobUpdated?.()
        if (
          previousStatus
          && ["RUNNING", "QUEUED"].includes(previousStatus)
          && !["RUNNING", "QUEUED"].includes(nextStatus)
        ) {
          onDataChanged?.()
        }
      }
    } else if (res.error) {
      if (res.status === 429) {
        const now = Date.now()
        if (now - lastRateLimitToastAtRef.current > 20_000) {
          onToastRef.current?.("Too many refresh requests. Auto-refresh paused.", "destructive")
          lastRateLimitToastAtRef.current = now
        }
        setAutoRefresh(false)
      } else {
        onToastRef.current?.(res.error, "destructive")
      }
      setRenderReport(null)
    }
    setLoading(false)
    inFlightRef.current = false
  }, [projectId, jobId, onJobUpdated, onDataChanged])

  // Initial load
  useEffect(() => {
    if (isOpen && jobId) {
      setLoading(true)
      setJob(null)
      setRenderReport(null)
      lastStatusRef.current = null
      fetchJob()
    }
  }, [isOpen, jobId, fetchJob])

  // Polling
  useEffect(() => {
    if (intervalRef.current) {
      clearInterval(intervalRef.current)
      intervalRef.current = null
    }

    if (isOpen && autoRefresh && isRunning) {
      const pollMs = job?.status === "QUEUED" ? 10_000 : 5_000
      intervalRef.current = setInterval(fetchJob, pollMs)
    }

    return () => {
      if (intervalRef.current) {
        clearInterval(intervalRef.current)
      }
    }
  }, [isOpen, autoRefresh, isRunning, fetchJob, job?.status])

  const handleCancel = async () => {
    if (!projectId || !jobId) return
    setCancelling(true)
    const res = await cancelCrawlJob(projectId, jobId)
    if (res.error) {
      onToast?.(res.error, "destructive")
    } else {
      onToast?.("Cancel requested")
      setJob((prev) =>
        prev
          ? {
              ...prev,
              cancel_requested_at: res.data?.cancel_requested_at ?? new Date().toISOString(),
            }
          : prev,
      )
      fetchJob()
      onJobUpdated?.()
    }
    setCancelling(false)
  }

  if (!isOpen || !jobId) return null

  return (
    <>
      {/* Overlay */}
      <div className="fixed inset-0 bg-[rgb(0_0_0/0.72)] z-40 transition-opacity duration-[240ms] ease-[var(--e-out-quart)]" onClick={onClose} />

      {/* Drawer */}
      <div className="fixed right-0 top-0 bottom-0 w-full max-w-2xl bg-background border-l border-hair-2 shadow-[-32px_0_80px_-32px_rgb(0_0_0/0.9)] z-50 overflow-y-auto">
        {/* Header */}
        <div className="sticky top-0 bg-background border-b border-hair p-6 flex items-center justify-between z-10">
          <div>
            <h2 className="text-xl font-bold">Crawl Job Details</h2>
            {job && (
              <p className="text-sm text-ink-3 mt-1 font-data">{shortId(job.id)}</p>
            )}
          </div>
          <button onClick={onClose} className="p-2 rounded-lg text-ink-3 transition-colors duration-[240ms] ease-[var(--e-out-quart)] hover:bg-[var(--s-raised)] hover:text-[var(--ink-1)]">
            <X className="h-5 w-5" />
            <span className="sr-only">Close drawer</span>
          </button>
        </div>

        {/* Top Controls */}
        <div className="px-6 py-3 border-b border-hair flex items-center justify-between flex-wrap gap-3">
          <div className="flex items-center gap-4">
            <label className="flex items-center gap-2 text-sm">
              <Switch
                checked={autoRefresh}
                onCheckedChange={setAutoRefresh}
              />
              <span className="text-xs text-muted-foreground">Auto-refresh</span>
            </label>
            <Button variant="outline" size="sm" onClick={fetchJob} disabled={loading}>
              <RefreshCw className="h-3.5 w-3.5 mr-1.5" />
              Refresh
            </Button>
          </div>
          {isRunning && (
            <AlertDialog>
              <AlertDialogTrigger asChild>
                <Button
                  variant="outline"
                  size="sm"
                  disabled={cancelling || isCancelling}
                  className="text-[var(--bad)] border-[var(--bad-line)] hover:bg-[var(--bad-bg)] hover:text-[var(--bad)]"
                >
                  {cancelling || isCancelling ? (
                    <Loader2 className="h-3.5 w-3.5 mr-1.5 animate-spin" />
                  ) : (
                    <Ban className="h-3.5 w-3.5 mr-1.5" />
                  )}
                  {isCancelling ? "Cancelling..." : "Cancel Job"}
                </Button>
              </AlertDialogTrigger>
              <AlertDialogContent>
                <AlertDialogHeader>
                  <AlertDialogTitle>Cancel this crawl job?</AlertDialogTitle>
                  <AlertDialogDescription>
                    This stops the current scan. URLs already processed remain saved, but the remaining queue will not run.
                  </AlertDialogDescription>
                </AlertDialogHeader>
                <AlertDialogFooter>
                  <AlertDialogCancel>Keep running</AlertDialogCancel>
                  <AlertDialogAction onClick={handleCancel}>Confirm cancel</AlertDialogAction>
                </AlertDialogFooter>
              </AlertDialogContent>
            </AlertDialog>
          )}
        </div>

        {/* Content */}
        <div className="p-6 space-y-6">
          {loading || !job ? (
            <div className="space-y-4">
              <div className="grid grid-cols-3 gap-3">
                {[...Array(6)].map((_, i) => (
                  <Skeleton key={i} className="h-16 w-full rounded-lg" />
                ))}
              </div>
              <Skeleton className="h-40 w-full" />
            </div>
          ) : (
            <>
              {/* Status line */}
              <div className="flex items-center gap-3">
                <StatusBadge status={displayStatus} />
                <Badge variant="outline" className="text-xs">{job.strategy}</Badge>
                <span className="font-data tabular text-xs text-muted-foreground">
                  Created {new Date(job.created_at).toLocaleString()}
                </span>
              </div>

              {isCancelling ? (
                <Alert>
                  <AlertDescription>
                    Cancellation requested. Waiting for the current crawl step to stop safely.
                  </AlertDescription>
                </Alert>
              ) : null}

              {job.status === "FAILED" && job.failure_reason ? (
                <Alert variant="destructive" className="border-[var(--bad-line)] bg-[var(--bad-bg)]">
                  <AlertDescription>{job.failure_reason}</AlertDescription>
                </Alert>
              ) : null}

              {/* Stats KPI grid */}
              <div>
                <h3 className="th-label mb-3">Statistics</h3>
                <p className="mb-3 text-xs text-muted-foreground">
                  &quot;URLs Handled&quot; includes pages that were loaded and pages the crawler skipped on purpose.
                  &quot;Pages Loaded&quot; counts only pages whose content was actually fetched.
                </p>
                <div className="mb-3">
                  <RenderCoverageSummary stats={job.stats} report={renderReport} />
                </div>
                <StatsGrid stats={job.stats} />
              </div>

              {/* Config */}
              <div>
                <h3 className="th-label mb-3">Configuration</h3>
                <div className="rounded-lg border border-hair bg-[var(--s-card)] p-4">
                  <ConfigSection config={job.config} />
                </div>
              </div>

              {/* Tabs: URLs & Errors */}
              <Tabs value={activeTab} onValueChange={setActiveTab}>
                <TabsList>
                  <TabsTrigger value="urls">URLs</TabsTrigger>
                  <TabsTrigger value="errors">Errors</TabsTrigger>
                </TabsList>
                <TabsContent value="urls" className="mt-4">
                  <CrawlUrlsTab
                    projectId={projectId}
                    jobId={job.id}
                    refreshKey={`${job.updated_at ?? ""}:${job.status}:${job.stats.fetched_ok ?? 0}:${job.stats.failed ?? 0}`}
                  />
                </TabsContent>
                <TabsContent value="errors" className="mt-4">
                  <CrawlErrorsTab
                    projectId={projectId}
                    jobId={job.id}
                    refreshKey={`${job.updated_at ?? ""}:${job.status}:${job.stats.failed ?? 0}`}
                  />
                </TabsContent>
              </Tabs>
            </>
          )}
        </div>
      </div>
    </>
  )
}
