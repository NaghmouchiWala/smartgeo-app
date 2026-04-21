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
  onDataChanged?: () => void
}

export function DashboardCrawlTab({ projectId, onDataChanged }: DashboardCrawlTabProps) {
  const [jobs, setJobs] = useState<CrawlJob[]>([])
  const [loadingJobs, setLoadingJobs] = useState(true)
  const [isSubmitting, setIsSubmitting] = useState(false)
  const [selectedJobId, setSelectedJobId] = useState<string | null>(null)
  const [drawerOpen, setDrawerOpen] = useState(false)
  const formRef = useRef<HTMLDivElement>(null)
  const { toast } = useToast()

  const fetchJobs = useCallback(async () => {
    const res = await listCrawlJobs(projectId)
    if (res.data) {
      const nextJobs = Array.isArray(res.data) ? res.data : []
      setJobs((prevJobs) => {
        const previousById = new Map(prevJobs.map((job) => [job.id, job.status]))
        const hasTerminalTransition = nextJobs.some((job) => {
          const previousStatus = previousById.get(job.id)
          return (
            (previousStatus === "RUNNING" || previousStatus === "QUEUED")
            && !["RUNNING", "QUEUED"].includes(job.status)
          )
        })
        if (hasTerminalTransition) {
          onDataChanged?.()
        }
        return nextJobs
      })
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
  const hasActiveJob = !!activeJob
  const hasCancellingJob = !!(activeJob && activeJob.cancel_requested_at)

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
