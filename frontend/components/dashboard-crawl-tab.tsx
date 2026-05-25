"use client"

import { useState, useEffect, useCallback, useRef } from "react"
import { StartScanForm } from "@/components/crawl-start-scan-form"
import { CrawlJobTable } from "@/components/crawl-job-table"
import { CrawlJobDrawer } from "@/components/crawl-job-drawer"
import { createCrawlJob, getRenderCoverageReport, listCrawlJobs } from "@/lib/crawl-api"
import { fetchJSON } from "@/lib/api-client"
import { useToast } from "@/hooks/use-toast"
import type { CrawlJob, CreateCrawlJobPayload, RenderCoveragePageTypeBucket, RenderCoverageReport } from "@/lib/crawl-types"

interface DashboardCrawlTabProps {
  projectId: string
  onDataChanged?: () => void
}

export function DashboardCrawlTab({ projectId, onDataChanged }: DashboardCrawlTabProps) {
  const [jobs, setJobs] = useState<CrawlJob[]>([])
  const [actionQuality, setActionQuality] = useState<ActionQualitySummary | null>(null)
  const [renderCoverage, setRenderCoverage] = useState<RenderCoverageReport | null>(null)
  const [previousRenderCoverage, setPreviousRenderCoverage] = useState<RenderCoverageReport | null>(null)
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

  const completedJobs = jobs.filter((job) => job.status === "DONE")
  const activeJob = jobs.find((job) => job.status === "RUNNING" || job.status === "QUEUED")
  const latestCompletedJob = completedJobs[0]
  const previousCompletedJob = completedJobs[1] ?? null
  const qualityJob = latestCompletedJob ?? activeJob ?? null
  const qualityJobId = qualityJob?.id ?? null
  const previousCompletedJobId = previousCompletedJob?.id ?? null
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

  useEffect(() => {
    if (!qualityJobId) {
      setRenderCoverage(null)
      return
    }
    const jobId = qualityJobId
    let cancelled = false
    async function fetchRenderCoverage() {
      const res = await getRenderCoverageReport(projectId, jobId)
      if (cancelled) return
      setRenderCoverage(res.data ?? null)
    }
    void fetchRenderCoverage()
    return () => {
      cancelled = true
    }
  }, [projectId, qualityJobId])

  useEffect(() => {
    if (!previousCompletedJobId) {
      setPreviousRenderCoverage(null)
      return
    }
    const jobId = previousCompletedJobId
    let cancelled = false
    async function fetchPreviousRenderCoverage() {
      const res = await getRenderCoverageReport(projectId, jobId)
      if (cancelled) return
      setPreviousRenderCoverage(res.data ?? null)
    }
    void fetchPreviousRenderCoverage()
    return () => {
      cancelled = true
    }
  }, [projectId, previousCompletedJobId])

  return (
    <div className="min-w-0 space-y-5 p-4 sm:space-y-6 sm:p-6">
      <div ref={formRef}>
        <StartScanForm
          onSubmit={handleCreateJob}
          isSubmitting={isSubmitting}
          hasActiveJob={hasActiveJob}
          hasCancellingJob={hasCancellingJob}
        />
      </div>

      <CrawlQualityPanel
        job={qualityJob}
        previousJob={previousCompletedJob}
        actionQuality={actionQuality}
        renderCoverage={renderCoverage}
        previousRenderCoverage={previousRenderCoverage}
      />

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
  media_target_not_resolved: "Image needs to be matched to a site media item",
  alt_text_suggestion_missing: "Needs a specific alt-text suggestion",
  alt_text_decorative_review: "Likely logo or decorative image",
  alt_text_media_matched_review: "Image matched to WordPress media and needs review",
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
  previousJob,
  actionQuality,
  renderCoverage,
  previousRenderCoverage,
}: {
  job: CrawlJob | null
  previousJob: CrawlJob | null
  actionQuality: ActionQualitySummary | null
  renderCoverage: RenderCoverageReport | null
  previousRenderCoverage: RenderCoverageReport | null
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
  const liveRenderStillWaiting = renderCoverage
    ? statNumber(renderCoverage.by_priority.high.still_needs_browser) +
      statNumber(renderCoverage.by_priority.normal.still_needs_browser) +
      statNumber(renderCoverage.by_priority.low.still_needs_browser)
    : renderRequired
  const liveRenderCapacityBusy = renderCoverage
    ? statNumber(renderCoverage.by_priority.high.capacity_busy) +
      statNumber(renderCoverage.by_priority.normal.capacity_busy) +
      statNumber(renderCoverage.by_priority.low.capacity_busy)
    : renderCapacityBusy
  const recoveredByBrowser = renderCoverage
    ? statNumber(renderCoverage.by_priority.high.recovered_by_browser) +
      statNumber(renderCoverage.by_priority.normal.recovered_by_browser) +
      statNumber(renderCoverage.by_priority.low.recovered_by_browser)
    : renderSucceeded
  const recoveredCapacityWaits = renderCapacityBusy > 0 && liveRenderCapacityBusy === 0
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
          label="JavaScript page recovery"
          value={renderAttempted > 0 ? `${recoveredByBrowser} loaded` : "Not needed"}
          detail={
            liveRenderStillWaiting + liveRenderCapacityBusy > 0
              ? `${liveRenderStillWaiting + liveRenderCapacityBusy} pages still waiting`
              : recoveredCapacityWaits
                ? `${renderCapacityBusy} capacity wait resolved`
                : "No pages currently waiting"
          }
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

      <RenderRecoveryByPageType report={renderCoverage} />

      <PagesNotLoadedSummary report={renderCoverage} />

      <CrawlRunComparison
        currentJob={job}
        previousJob={previousJob}
        currentRenderCoverage={renderCoverage}
        previousRenderCoverage={previousRenderCoverage}
      />
    </div>
  )
}

function PagesNotLoadedSummary({ report }: { report: RenderCoverageReport | null }) {
  const failureSummary = report?.non_render_failures
  const total = statNumber(failureSummary?.total)
  if (!report || total <= 0) {
    return null
  }

  const reasons = Array.isArray(failureSummary?.top_reasons) ? failureSummary.top_reasons.slice(0, 3) : []

  return (
    <div className="mt-4 rounded-lg border border-amber-100 bg-amber-50/60 p-4">
      <div className="flex flex-col gap-1 sm:flex-row sm:items-start sm:justify-between">
        <div>
          <p className="text-sm font-semibold text-slate-950">Pages not loaded</p>
          <p className="text-xs text-slate-700">
            {failureSummary?.summary ?? `${total} pages failed for reasons outside JavaScript loading.`}
          </p>
        </div>
        <span className="rounded-full border border-amber-200 bg-white px-3 py-1 text-xs font-medium text-amber-800">
          {total} pages
        </span>
      </div>
      {reasons.length > 0 ? (
        <div className="mt-3 grid gap-2 md:grid-cols-3">
          {reasons.map((reason) => (
            <div key={reason.code} className="rounded-lg border border-amber-100 bg-white p-3">
              <p className="text-xs font-medium text-slate-500">{reason.label}</p>
              <p className="mt-1 text-lg font-semibold text-slate-950">{reason.count}</p>
              <p className="text-xs text-slate-500">Needs crawl review, not more JavaScript loading</p>
            </div>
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

const PAGE_TYPE_LABELS: Record<string, string> = {
  product: "Product pages",
  category: "Category pages",
  landing: "Landing pages",
  article: "Articles",
  guide: "Guides",
  support: "Support pages",
  home: "Homepage",
  utility: "Utility pages",
  other: "Other pages",
}

const PAGE_TYPE_ORDER = ["product", "category", "landing", "article", "guide", "support", "home", "utility", "other"]

function pageTypeLabel(pageType: string): string {
  return PAGE_TYPE_LABELS[pageType] ?? `${pageType.replaceAll("_", " ")} pages`
}

function sortedPageTypeBuckets(report: RenderCoverageReport): RenderCoveragePageTypeBucket[] {
  const buckets = Object.values(report.by_page_type ?? {})
  return buckets.sort((a, b) => {
    const orderDelta = PAGE_TYPE_ORDER.indexOf(a.page_type) - PAGE_TYPE_ORDER.indexOf(b.page_type)
    if (PAGE_TYPE_ORDER.includes(a.page_type) && PAGE_TYPE_ORDER.includes(b.page_type) && orderDelta !== 0) {
      return orderDelta
    }
    if (PAGE_TYPE_ORDER.includes(a.page_type)) return -1
    if (PAGE_TYPE_ORDER.includes(b.page_type)) return 1
    return b.total_urls - a.total_urls
  })
}

function RenderRecoveryByPageType({ report }: { report: RenderCoverageReport | null }) {
  if (!report || Object.keys(report.by_page_type ?? {}).length === 0) {
    return null
  }

  const buckets = sortedPageTypeBuckets(report).slice(0, 5)
  const remainingAttention = buckets.reduce(
    (sum, bucket) => sum + statNumber(bucket.still_needs_browser) + statNumber(bucket.capacity_busy),
    0,
  )

  return (
    <div className="mt-4 rounded-lg border border-blue-100 bg-white/75 p-4">
      <div className="flex flex-col gap-1 sm:flex-row sm:items-start sm:justify-between">
        <div>
          <p className="text-sm font-semibold text-slate-950">Recovered pages by type</p>
          <p className="text-xs text-slate-600">
            Latest crawl coverage for pages that needed JavaScript to load.
          </p>
        </div>
        <span className="rounded-full border border-blue-100 bg-blue-50 px-3 py-1 text-xs font-medium text-blue-800">
          {remainingAttention > 0 ? `${remainingAttention} still waiting` : "No pages waiting"}
        </span>
      </div>
      <div className="mt-3 grid gap-2 md:grid-cols-2 xl:grid-cols-5">
        {buckets.map((bucket) => {
          const needsAttention = statNumber(bucket.still_needs_browser) + statNumber(bucket.capacity_busy)
          return (
            <div key={bucket.page_type} className="rounded-lg border border-slate-200 bg-white p-3">
              <p className="text-xs font-medium text-slate-500">{pageTypeLabel(bucket.page_type)}</p>
              <p className="mt-1 text-lg font-semibold text-slate-950">{bucket.recovered_by_browser}</p>
              <p className="text-xs text-slate-500">
                {needsAttention > 0
                  ? `${needsAttention} still waiting`
                  : `${bucket.total_urls} checked, none waiting`}
              </p>
            </div>
          )
        })}
      </div>
    </div>
  )
}

function renderRecoveredTotal(report: RenderCoverageReport | null, fallbackStats?: CrawlJob["stats"]): number {
  if (!report) return statNumber(fallbackStats?.render_succeeded)
  return (
    statNumber(report.by_priority.high.recovered_by_browser) +
    statNumber(report.by_priority.normal.recovered_by_browser) +
    statNumber(report.by_priority.low.recovered_by_browser)
  )
}

function renderAttentionTotal(report: RenderCoverageReport | null, fallbackStats?: CrawlJob["stats"]): number {
  if (!report) {
    return statNumber(fallbackStats?.render_required) + statNumber(fallbackStats?.render_budget_exhausted)
  }
  return (
    statNumber(report.by_priority.high.still_needs_browser) +
    statNumber(report.by_priority.normal.still_needs_browser) +
    statNumber(report.by_priority.low.still_needs_browser) +
    statNumber(report.by_priority.high.capacity_busy) +
    statNumber(report.by_priority.normal.capacity_busy) +
    statNumber(report.by_priority.low.capacity_busy)
  )
}

function actionCountForJob(job: CrawlJob): number {
  const stats = job.stats ?? {}
  return Math.max(statNumber(stats.action_surfaced_total), statNumber(stats.actions_created))
}

function crawlLimit(job: CrawlJob): number | null {
  const value = job.config?.max_urls_total
  return typeof value === "number" && Number.isFinite(value) ? value : null
}

function deltaText(delta: number, lowerIsBetter = false): { text: string; tone: "good" | "bad" | "neutral" } {
  if (delta === 0) return { text: "No change", tone: "neutral" }
  const absolute = Math.abs(delta)
  const direction = delta > 0 ? "more" : "fewer"
  const isGood = lowerIsBetter ? delta < 0 : delta > 0
  return {
    text: `${absolute} ${direction}`,
    tone: isGood ? "good" : "bad",
  }
}

function crawlComparisonDiagnosis({
  currentLimit,
  previousLimit,
  currentRecovered,
  previousRecovered,
  currentAttention,
  currentFailed,
  previousFailed,
}: {
  currentLimit: number | null
  previousLimit: number | null
  currentRecovered: number
  previousRecovered: number
  currentAttention: number
  currentFailed: number
  previousFailed: number
}): { title: string; detail: string; tone: "good" | "warning" | "neutral" } {
  const scopeChanged = currentLimit !== previousLimit
  const largerCrawl = currentLimit !== null && previousLimit !== null && currentLimit > previousLimit
  const recoveredDelta = currentRecovered - previousRecovered
  const failedDelta = currentFailed - previousFailed

  if (currentAttention > 0) {
    return {
      title: "Some JavaScript pages still need loading",
      detail: `${currentAttention} pages are still waiting for JavaScript loading before the crawl can be trusted fully.`,
      tone: "warning",
    }
  }

  if (largerCrawl && recoveredDelta > 0) {
    return {
      title: "Coverage held up on a larger crawl",
      detail: `The latest crawl loaded ${recoveredDelta} more JavaScript pages with no pages left waiting.`,
      tone: "good",
    }
  }

  if (!scopeChanged && recoveredDelta > 0 && failedDelta <= 0) {
    return {
      title: "Render coverage improved",
      detail: `The latest crawl recovered ${recoveredDelta} more JavaScript pages without adding failed pages.`,
      tone: "good",
    }
  }

  if (!scopeChanged && failedDelta > 0) {
    return {
      title: "More pages failed this run",
      detail: `${failedDelta} more pages failed than the previous crawl. Review crawl errors before trusting the comparison.`,
      tone: "warning",
    }
  }

  return {
    title: "Coverage is stable",
    detail: scopeChanged
      ? "No JavaScript pages are waiting. Because crawl size changed, use the deltas as directional signals."
      : "No JavaScript pages are waiting and the main crawl health signals are unchanged.",
    tone: "neutral",
  }
}

function CrawlRunComparison({
  currentJob,
  previousJob,
  currentRenderCoverage,
  previousRenderCoverage,
}: {
  currentJob: CrawlJob
  previousJob: CrawlJob | null
  currentRenderCoverage: RenderCoverageReport | null
  previousRenderCoverage: RenderCoverageReport | null
}) {
  if (!previousJob || currentJob.status !== "DONE") {
    return null
  }

  const currentStats = currentJob.stats ?? {}
  const previousStats = previousJob.stats ?? {}
  const currentLoaded = statNumber(currentStats.pages_loaded)
  const previousLoaded = statNumber(previousStats.pages_loaded)
  const currentFailed = statNumber(currentStats.failed)
  const previousFailed = statNumber(previousStats.failed)
  const currentActions = actionCountForJob(currentJob)
  const previousActions = actionCountForJob(previousJob)
  const currentRecovered = renderRecoveredTotal(currentRenderCoverage, currentStats)
  const previousRecovered = renderRecoveredTotal(previousRenderCoverage, previousStats)
  const currentAttention = renderAttentionTotal(currentRenderCoverage, currentStats)
  const currentLimit = crawlLimit(currentJob)
  const previousLimit = crawlLimit(previousJob)
  const scopeChanged = currentLimit !== previousLimit
  const diagnosis = crawlComparisonDiagnosis({
    currentLimit,
    previousLimit,
    currentRecovered,
    previousRecovered,
    currentAttention,
    currentFailed,
    previousFailed,
  })
  const diagnosisClass =
    diagnosis.tone === "good"
      ? "border-emerald-200 bg-emerald-50 text-emerald-900"
      : diagnosis.tone === "warning"
        ? "border-amber-200 bg-amber-50 text-amber-900"
        : "border-slate-200 bg-slate-50 text-slate-800"

  return (
    <div className="mt-4 rounded-lg border border-slate-200 bg-white/80 p-4">
      <div className="flex flex-col gap-1 sm:flex-row sm:items-start sm:justify-between">
        <div>
          <p className="text-sm font-semibold text-slate-950">Compared with previous crawl</p>
          <p className="text-xs text-slate-600">
            Latest completed crawl compared with job {previousJob.id.slice(0, 8)}.
          </p>
        </div>
        {scopeChanged ? (
          <span className="rounded-full border border-amber-200 bg-amber-50 px-3 py-1 text-xs font-medium text-amber-800">
            Crawl size changed
          </span>
        ) : (
          <span className="rounded-full border border-emerald-200 bg-emerald-50 px-3 py-1 text-xs font-medium text-emerald-800">
            Same crawl size
          </span>
        )}
      </div>
      <div className="mt-3 grid gap-2 md:grid-cols-2 xl:grid-cols-4">
        <ComparisonMetric label="Pages loaded" current={currentLoaded} delta={currentLoaded - previousLoaded} />
        <ComparisonMetric label="Pages failed" current={currentFailed} delta={currentFailed - previousFailed} lowerIsBetter />
        <ComparisonMetric label="JavaScript pages loaded" current={currentRecovered} delta={currentRecovered - previousRecovered} />
        <ComparisonMetric label="Fixes found" current={currentActions} delta={currentActions - previousActions} />
      </div>
      <div className={`mt-3 rounded-lg border p-3 ${diagnosisClass}`}>
        <p className="text-sm font-semibold">{diagnosis.title}</p>
        <p className="mt-1 text-xs">{diagnosis.detail}</p>
      </div>
      {scopeChanged ? (
        <p className="mt-3 text-xs text-slate-500">
          Treat this as directional only because the crawl limit changed between runs.
        </p>
      ) : null}
    </div>
  )
}

function ComparisonMetric({
  label,
  current,
  delta,
  lowerIsBetter = false,
}: {
  label: string
  current: number
  delta: number
  lowerIsBetter?: boolean
}) {
  const deltaInfo = deltaText(delta, lowerIsBetter)
  const deltaClass =
    deltaInfo.tone === "good"
      ? "text-emerald-700"
      : deltaInfo.tone === "bad"
        ? "text-rose-700"
        : "text-slate-500"

  return (
    <div className="rounded-lg border border-slate-200 bg-white p-3">
      <p className="text-xs font-medium text-slate-500">{label}</p>
      <p className="mt-1 text-lg font-semibold text-slate-950">{current}</p>
      <p className={`text-xs font-medium ${deltaClass}`}>{deltaInfo.text}</p>
    </div>
  )
}
