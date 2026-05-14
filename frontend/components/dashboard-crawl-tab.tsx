"use client"

import { useState, useEffect, useCallback, useRef } from "react"
import { StartScanForm } from "@/components/crawl-start-scan-form"
import { CrawlJobTable } from "@/components/crawl-job-table"
import { CrawlJobDrawer } from "@/components/crawl-job-drawer"
import { createCrawlJob, listCrawlJobs } from "@/lib/crawl-api"
import { fetchJSON } from "@/lib/api-client"
import { useToast } from "@/hooks/use-toast"
import type { CrawlJob, CreateCrawlJobPayload } from "@/lib/crawl-types"

interface DashboardCrawlTabProps {
  projectId: string
  onDataChanged?: () => void
}

export function DashboardCrawlTab({ projectId, onDataChanged }: DashboardCrawlTabProps) {
  const [jobs, setJobs] = useState<CrawlJob[]>([])
  const [actionQuality, setActionQuality] = useState<ActionQualitySummary | null>(null)
  const [loadingJobs, setLoadingJobs] = useState(true)
  const [isSubmitting, setIsSubmitting] = useState(false)
  const [selectedJobId, setSelectedJobId] = useState<string | null>(null)
  const [drawerOpen, setDrawerOpen] = useState(false)
  const formRef = useRef<HTMLDivElement>(null)
  const jobsRef = useRef<CrawlJob[]>([])
  const { toast } = useToast()

  const fetchJobs = useCallback(async () => {
    const res = await listCrawlJobs(projectId)
    if (res.data) {
      const nextJobs = Array.isArray(res.data) ? res.data : []
      const previousById = new Map(jobsRef.current.map((job) => [job.id, job.status]))
      const hasTerminalTransition = nextJobs.some((job) => {
        const previousStatus = previousById.get(job.id)
        return (
          (previousStatus === "RUNNING" || previousStatus === "QUEUED")
          && !["RUNNING", "QUEUED"].includes(job.status)
        )
      })
      jobsRef.current = nextJobs
      setJobs(nextJobs)
      if (hasTerminalTransition) {
        onDataChanged?.()
      }
    } else if (res.error) {
      toast({ title: "Failed to load crawl jobs", description: res.error, variant: "destructive" })
    }
    setLoadingJobs(false)
  }, [onDataChanged, projectId, toast])

  useEffect(() => {
    void fetchJobs()
  }, [fetchJobs])

  useEffect(() => {
    if (!jobs.some((job) => job.status === "RUNNING" || job.status === "QUEUED")) {
      return
    }
    const interval = window.setInterval(() => {
      void fetchJobs()
    }, 5000)
    return () => window.clearInterval(interval)
  }, [fetchJobs, jobs])

  const handleCreateJob = async (payload: CreateCrawlJobPayload) => {
    setIsSubmitting(true)
    const res = await createCrawlJob(projectId, payload)
    if (res.data) {
      toast({ title: "Scan started", description: `Job ${res.data.id.slice(0, 8)} created.` })
      await fetchJobs()
      setSelectedJobId(res.data.id)
      setDrawerOpen(true)
    } else if (res.error) {
      toast({ title: "Failed to start scan", description: res.error, variant: "destructive" })
    }
    setIsSubmitting(false)
  }

  const handleViewJob = (job: CrawlJob) => {
    setSelectedJobId(job.id)
    setDrawerOpen(true)
  }

  const handleDrawerClose = () => {
    setDrawerOpen(false)
    setSelectedJobId(null)
  }

  const handleToast = (msg: string, variant?: "default" | "destructive") => {
    toast({ title: msg, variant: variant ?? "default" })
  }

  const scrollToForm = () => {
    formRef.current?.scrollIntoView({ behavior: "smooth" })
  }

  const activeJob = jobs.find((job) => job.status === "RUNNING" || job.status === "QUEUED")
  const latestCompletedJob = jobs.find((job) => job.status === "DONE")
  const hasActiveJob = !!activeJob
  const hasCancellingJob = !!(activeJob && activeJob.cancel_requested_at)

  useEffect(() => {
    if (!latestCompletedJob) {
      setActionQuality(null)
      return
    }
    let cancelled = false
    async function fetchActionQuality() {
      const res = await fetchJSON<ActionQualityResponse>(
        `/projects/${projectId}/actions/prioritized`,
        {
          limit: 1,
          scan_scope: "latest_completed",
        },
        { autoLogoutOn401: false },
      )
      if (cancelled) return
      if (res.data) {
        setActionQuality({
          visibleTotal: Number(res.data.total ?? 0),
          suppressedByReason: res.data.quality_counts?.suppressed?.by_reason ?? {},
        })
      }
    }
    void fetchActionQuality()
    return () => {
      cancelled = true
    }
  }, [latestCompletedJob, projectId])

  return (
    <div className="p-6 space-y-6">
      <div ref={formRef}>
        <StartScanForm
          onSubmit={handleCreateJob}
          isSubmitting={isSubmitting}
          hasActiveJob={hasActiveJob}
          hasCancellingJob={hasCancellingJob}
        />
      </div>

      <CrawlQualityPanel job={latestCompletedJob ?? activeJob ?? null} actionQuality={actionQuality} />

      <CrawlJobTable jobs={jobs} loading={loadingJobs} onViewJob={handleViewJob} onStartScanClick={scrollToForm} />

      <CrawlJobDrawer
        projectId={projectId}
        jobId={selectedJobId}
        isOpen={drawerOpen}
        onClose={handleDrawerClose}
        onJobUpdated={fetchJobs}
        onDataChanged={onDataChanged}
        onToast={handleToast}
      />
    </div>
  )
}

interface ActionQualityResponse {
  total?: number
  quality_counts?: {
    suppressed?: {
      total?: number
      by_reason?: Record<string, number>
    }
  }
}

interface ActionQualitySummary {
  visibleTotal: number
  suppressedByReason: Record<string, number>
}

function statNumber(value: unknown): number {
  const parsed = Number(value ?? 0)
  return Number.isFinite(parsed) ? parsed : 0
}

function pct(part: number, total: number): string {
  if (total <= 0) return "0%"
  return `${Math.round((part / total) * 100)}%`
}

const QUALITY_REASON_LABELS: Record<string, string> = {
  snapshot_untrusted: "Page evidence was not reliable enough",
  render_required: "Page still needs browser rendering",
  render_budget_exhausted: "Browser render capacity was busy",
  quality_gate_failed: "Hidden by safety checks",
  payload_unsafe: "Hidden by safety checks",
  manual_review_required: "Manual review required",
  stale_data: "Needs a fresh audit",
  search_console_not_connected: "Search Console not connected",
  search_console_sync_pending: "Waiting for Search Console data",
  no_search_console_data_for_page: "No Search Console data for this page yet",
  low_impressions: "Not enough search data to measure",
  unsafe_payload: "Hidden because the proposed change was not safe enough",
  url_or_utility_suppressed: "Hidden because the page is not useful for review",
  title_would_drop_protected_tokens: "Hidden because the title could lose important terms",
  template_not_actionable: "Hidden because the group was not specific enough",
  duplicate_or_low_value: "Hidden because it was duplicate or low value",
}

function qualityReasonLabel(reason: string): string {
  return QUALITY_REASON_LABELS[reason] ?? "Hidden by safety checks"
}

function CrawlQualityPanel({
  job,
  actionQuality,
}: {
  job: CrawlJob | null
  actionQuality: ActionQualitySummary | null
}) {
  if (!job) {
    return null
  }

  const stats = job.stats ?? {}
  const sitemapAudited = statNumber(stats.sitemap_audited)
  const crawlAudited = statNumber(stats.crawl_audited)
  const bothAudited = statNumber(stats.both_sources_audited)
  const auditedTotal = Math.max(statNumber(stats.audits_done), sitemapAudited + crawlAudited - bothAudited)
  const unreliableSnapshots = statNumber(stats.unreliable_snapshots)
  const errorSnapshots = statNumber(stats.error_snapshots)
  const mediaRejected = statNumber(stats.sitemap_noise_rejected)
  const renderAttempted = statNumber(stats.render_attempted)
  const renderSucceeded = statNumber(stats.render_succeeded)
  const renderRequired = statNumber(stats.render_required)
  const renderCapacityBusy = statNumber(stats.render_budget_exhausted)
  const hasJobActionStats = stats.action_surfaced_total !== undefined || stats.actions_created !== undefined
  const jobVisibleActions = Math.max(statNumber(stats.action_surfaced_total), statNumber(stats.actions_created))
  const visibleActions = hasJobActionStats ? jobVisibleActions : (actionQuality?.visibleTotal ?? 0)
  const crawlSuppressedByReason = stats.action_suppressed_reasons ?? {}
  const apiSuppressedByReason = actionQuality?.suppressedByReason ?? {}
  const suppressedByReason = Object.keys(crawlSuppressedByReason).length > 0 ? crawlSuppressedByReason : apiSuppressedByReason
  const suppressedTotal = Math.max(
    statNumber(stats.action_suppressed_total) + statNumber(stats.action_suppressed_by_gate_total),
    Object.values(suppressedByReason).reduce((sum, value) => sum + statNumber(value), 0),
  )
  const actionTotal = visibleActions + suppressedTotal
  const topSuppressionReasons = Object.entries(suppressedByReason)
    .sort((a, b) => statNumber(b[1]) - statNumber(a[1]))
    .slice(0, 3)

  return (
    <div className="rounded-xl border border-blue-100 bg-gradient-to-r from-blue-50 via-white to-slate-50 p-5 shadow-sm">
      <div className="flex flex-col gap-2 md:flex-row md:items-start md:justify-between">
        <div>
          <p className="text-xs font-semibold uppercase tracking-[0.2em] text-blue-700">Crawl quality</p>
          <h3 className="mt-2 text-lg font-semibold text-slate-950">
            {job.status === "DONE" ? "Latest completed crawl quality" : "Active crawl quality"}
          </h3>
          <p className="mt-1 text-sm text-slate-600">
            Shows page coverage, browser rendering, evidence quality, and which fixes are ready to review.
          </p>
        </div>
        <span className="rounded-full border border-blue-200 bg-white px-3 py-1 text-xs font-semibold text-blue-700">
          {String(job.config?.discovery_mode ?? "HYBRID").replaceAll("_", " ")}
        </span>
      </div>

      <div className="mt-5 grid gap-3 md:grid-cols-2 xl:grid-cols-5">
        <QualityMetric
          label="Audited source mix"
          value={`${sitemapAudited} sitemap / ${crawlAudited} crawl`}
          detail={`${pct(crawlAudited, auditedTotal)} real-crawl coverage`}
        />
        <QualityMetric
          label="Low-value URLs filtered"
          value={String(mediaRejected)}
          detail="Media and utility URLs kept out of the review queue"
        />
        <QualityMetric
          label="Browser-rendered pages"
          value={`${renderSucceeded} / ${renderAttempted}`}
          detail={renderCapacityBusy > 0 ? `${renderCapacityBusy} waited for capacity` : `${renderRequired} still need rendering`}
        />
        <QualityMetric
          label="Pages needing better evidence"
          value={String(unreliableSnapshots)}
          detail={`${errorSnapshots} looked like error or protected pages`}
        />
        <QualityMetric
          label="Ready vs hidden fixes"
          value={`${visibleActions} / ${suppressedTotal}`}
          detail={`${pct(suppressedTotal, actionTotal)} hidden by safety checks`}
        />
      </div>

      {topSuppressionReasons.length > 0 ? (
        <div className="mt-4 flex flex-wrap gap-2">
          {topSuppressionReasons.map(([reason, count]) => (
            <span key={reason} className="rounded-full border border-slate-200 bg-white px-3 py-1 text-xs text-slate-700">
              {qualityReasonLabel(reason)}: <strong>{count}</strong>
            </span>
          ))}
        </div>
      ) : null}
    </div>
  )
}

function QualityMetric({ label, value, detail }: { label: string; value: string; detail: string }) {
  return (
    <div className="rounded-lg border border-slate-200 bg-white p-4">
      <p className="text-xs font-medium uppercase tracking-[0.16em] text-slate-500">{label}</p>
      <p className="mt-2 text-xl font-semibold text-slate-950">{value}</p>
      <p className="mt-1 text-xs text-slate-500">{detail}</p>
    </div>
  )
}
