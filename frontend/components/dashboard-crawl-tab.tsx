"use client"

import { useState, useEffect, useCallback, useRef } from "react"
import { StartScanForm } from "@/components/crawl-start-scan-form"
import { CrawlJobTable } from "@/components/crawl-job-table"
import { CrawlJobDrawer } from "@/components/crawl-job-drawer"
import { createCrawlJob, listCrawlJobs } from "@/lib/crawl-api"
import { useToast } from "@/hooks/use-toast"
import type { CrawlJob, CreateCrawlJobPayload } from "@/lib/crawl-types"

interface DashboardCrawlTabProps {
  projectId: string
}

export function DashboardCrawlTab({ projectId }: DashboardCrawlTabProps) {
  const [jobs, setJobs] = useState<CrawlJob[]>([])
  const [loadingJobs, setLoadingJobs] = useState(true)
  const [isSubmitting, setIsSubmitting] = useState(false)
  const [selectedJobId, setSelectedJobId] = useState<string | null>(null)
  const [drawerOpen, setDrawerOpen] = useState(false)
  const formRef = useRef<HTMLDivElement>(null)
  const { toast } = useToast()

  // ── Fetch job list ─────────────────────────────────────────────
  const fetchJobs = useCallback(async () => {
    const res = await listCrawlJobs(projectId)
    if (res.data) {
      setJobs(Array.isArray(res.data) ? res.data : [])
    } else if (res.error) {
      toast({ title: "Failed to load crawl jobs", description: res.error, variant: "destructive" })
    }
    setLoadingJobs(false)
  }, [projectId, toast])

  useEffect(() => {
    fetchJobs()
  }, [fetchJobs])

  // ── Create job ─────────────────────────────────────────────────
  const handleCreateJob = async (payload: CreateCrawlJobPayload) => {
    setIsSubmitting(true)
    const res = await createCrawlJob(projectId, payload)
    if (res.data) {
      toast({ title: "Scan started", description: `Job ${res.data.id.slice(0, 8)} created.` })
      await fetchJobs()
      // Auto-open the new job in drawer
      setSelectedJobId(res.data.id)
      setDrawerOpen(true)
    } else if (res.error) {
      toast({ title: "Failed to start scan", description: res.error, variant: "destructive" })
    }
    setIsSubmitting(false)
  }

  // ── View job ───────────────────────────────────────────────────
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

  return (
    <div className="space-y-6">
      {/* Start Scan Form */}
      <div ref={formRef}>
        <StartScanForm onSubmit={handleCreateJob} isSubmitting={isSubmitting} />
      </div>

      {/* Job Queue */}
      <CrawlJobTable
        jobs={jobs}
        loading={loadingJobs}
        onViewJob={handleViewJob}
        onStartScanClick={scrollToForm}
      />

      {/* Job Details Drawer */}
      <CrawlJobDrawer
        projectId={projectId}
        jobId={selectedJobId}
        isOpen={drawerOpen}
        onClose={handleDrawerClose}
        onJobUpdated={fetchJobs}
        onToast={handleToast}
      />
    </div>
  )
}
