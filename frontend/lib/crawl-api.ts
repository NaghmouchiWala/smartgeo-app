import { fetchJSON } from "./api-client"
import type {
  CrawlJob,
  CreateCrawlJobPayload,
  CancelJobResponse,
  CrawlUrlsResponse,
  CrawlErrorsResponse,
  RenderCoverageReport,
} from "./crawl-types"

// ── Crawl Job CRUD ───────────────────────────────────────────────

export async function createCrawlJob(projectId: string, payload: CreateCrawlJobPayload) {
  return fetchJSON<CrawlJob>(`/projects/${projectId}/crawl-jobs`, undefined, {
    method: "POST",
    body: payload,
  })
}

export async function listCrawlJobs(
  projectId: string,
  limit = 20,
  offset = 0
) {
  return fetchJSON<CrawlJob[]>(
    `/projects/${projectId}/crawl-jobs`,
    { limit, offset }
  )
}

export async function getCrawlJob(projectId: string, jobId: string) {
  return fetchJSON<CrawlJob>(`/projects/${projectId}/crawl-jobs/${jobId}`)
}

export async function getRenderCoverageReport(projectId: string, jobId: string) {
  return fetchJSON<RenderCoverageReport>(
    `/projects/${projectId}/observability/render-coverage`,
    { job_id: jobId }
  )
}

export async function cancelCrawlJob(projectId: string, jobId: string) {
  return fetchJSON<CancelJobResponse>(
    `/projects/${projectId}/crawl-jobs/${jobId}/cancel`,
    undefined,
    { method: "POST" }
  )
}

// ── URLs & Errors ────────────────────────────────────────────────

export async function listJobUrls(
  projectId: string,
  jobId: string,
  params: {
    state?: string | null
    source?: string | null
    limit?: number
    offset?: number
  } = {}
) {
  const query: Record<string, string | number> = {
    limit: params.limit ?? 20,
    offset: params.offset ?? 0,
  }
  if (params.state) query.state = params.state
  if (params.source) query.source = params.source

  return fetchJSON<CrawlUrlsResponse>(
    `/projects/${projectId}/crawl-jobs/${jobId}/urls`,
    query
  )
}

export async function listJobErrors(
  projectId: string,
  jobId: string,
  limit = 20,
  offset = 0
) {
  return fetchJSON<CrawlErrorsResponse>(
    `/projects/${projectId}/crawl-jobs/${jobId}/errors`,
    { limit, offset }
  )
}
