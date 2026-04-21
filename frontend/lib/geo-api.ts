import { fetchJSON, type ApiResponse } from "@/lib/api-client"
import type {
  GeoActionSummary,
  GeoActionsSummary,
  GeoOpportunitiesResponse,
  GeoOpportunity,
  GeoOverview,
  GeoPageDetail,
  GeoPageListResponse,
  GeoPageQueryParams,
  PageIntent,
} from "@/lib/geo-types"

interface RawGeoOverviewResponse {
  project_id: string
  pages_analyzed: number
  averages: {
    geo_total_score: number
    answer_first_score: number
    citation_readiness_score: number
    entity_coverage_score: number
    freshness_score: number
    structure_score: number
  }
  score_distribution: Array<{ range: string; count: number }>
  intents_distribution: Array<{ intent: string; count: number }>
  prompt_test_coverage_ratio: number
  updated_at?: string | null
}

interface RawGeoPageItem {
  page_id: string
  url: string
  intent: string
  geo_total_score: number
  answer_first_score: number
  citation_readiness_score: number
  entity_coverage_score: number
  freshness_score: number
  structure_score: number
  seo_score?: number | null
  impressions?: number | null
  main_blocker?: string | null
  top_blockers?: string[]
  recommended_focus?: string | null
  geo_actions_count?: number
  geo_action_types?: string[]
  updated_at?: string | null
}

interface RawGeoActionsSummaryResponse {
  project_id: string
  pending_geo_actions: number
  top_geo_action_types: Array<{ type: string; count: number }>
}

interface RawGeoPageListResponse {
  items: RawGeoPageItem[]
  total: number
  limit: number
  offset: number
}

interface RawGeoActionSummary {
  id: string
  type: string
  status: string
  rationale?: string | null
  current?: unknown
  proposed?: unknown
  score_key?: string | null
  score_value?: number | null
}

interface RawGeoPageDetailResponse extends RawGeoPageItem {
  project_id: string
  prompt_test?: {
    prompts_tested?: number
    presence_score?: number
    facts_reused_score?: number
    attribution_score?: number
    geo_visibility_score?: number
    mock?: boolean
  }
  nlp_signals?: {
    topics?: Array<{ topic?: string } | string>
    entities?: Array<{ text?: string } | string>
  }
  quick_win_reason?: string | null
  geo_actions?: RawGeoActionSummary[]
}

interface RawGeoOpportunity {
  page_id: string
  url: string
  intent: string
  geo_total_score: number
  seo_score: number
  impressions: number
  opportunity_score: number
  recommended_focus: string
  main_blocker?: string | null
  top_blockers?: string[]
  geo_actions_count?: number
  geo_action_types?: string[]
  quick_win_reason?: string | null
}

interface RawGeoOpportunitiesResponse {
  items: RawGeoOpportunity[]
  total: number
  limit: number
  offset: number
}

function toPercent(value: number | undefined | null): number | undefined {
  if (value === undefined || value === null) {
    return undefined
  }
  if (value >= 0 && value <= 1) {
    return Math.round(value * 100)
  }
  return Math.round(value)
}

function normalizeIntent(intent: string | undefined): PageIntent {
  const normalized = (intent || "").toLowerCase()
  switch (normalized) {
    case "product":
    case "category":
    case "guide":
    case "faq":
    case "support":
    case "blog":
      return normalized as PageIntent
    default:
      return "other"
  }
}

function normalizeGeoPage(item: RawGeoPageItem) {
  return {
    pageId: item.page_id,
    url: item.url,
    intent: normalizeIntent(item.intent),
    geoTotalScore: toPercent(item.geo_total_score),
    answerFirst: toPercent(item.answer_first_score),
    citationReadiness: toPercent(item.citation_readiness_score),
    entityCoverage: toPercent(item.entity_coverage_score),
    freshness: toPercent(item.freshness_score),
    structure: toPercent(item.structure_score),
    seoScore: toPercent(item.seo_score),
    impressions: item.impressions ?? undefined,
    mainBlocker: item.main_blocker ?? undefined,
    topBlockers: item.top_blockers ?? [],
    recommendedFocus: item.recommended_focus ?? undefined,
    geoActionsCount: item.geo_actions_count ?? 0,
    geoActionTypes: item.geo_action_types ?? [],
    updatedAt: item.updated_at ?? undefined,
  }
}

function normalizeGeoAction(item: RawGeoActionSummary): GeoActionSummary {
  return {
    id: item.id,
    type: item.type,
    status: item.status,
    rationale: item.rationale ?? "",
    current: item.current ?? undefined,
    proposed: item.proposed ?? undefined,
    scoreKey: item.score_key ?? undefined,
    scoreValue: typeof item.score_value === "number" ? toPercent(item.score_value) : undefined,
  }
}

function mapApiResponse<TInput, TOutput>(
  response: ApiResponse<TInput>,
  transform: (input: TInput) => TOutput,
): ApiResponse<TOutput> {
  if (response.error || !response.data) {
    return { data: null, error: response.error, status: response.status }
  }
  return { data: transform(response.data), error: null, status: response.status }
}

function mapOpportunityImpact(score: number): "high" | "medium" | "low" {
  if (score >= 45) {
    return "high"
  }
  if (score >= 25) {
    return "medium"
  }
  return "low"
}

export async function getGeoOverview(projectId: string): Promise<ApiResponse<GeoOverview>> {
  const response = await fetchJSON<RawGeoOverviewResponse>(`/projects/${projectId}/geo/overview`)
  return mapApiResponse(response, (payload) => ({
    projectId: payload.project_id,
    pagesAnalyzed: payload.pages_analyzed,
    lastUpdated: payload.updated_at ?? undefined,
    promptTestCoverageRatio: payload.prompt_test_coverage_ratio ?? 0,
    averageScores: {
      geoTotalScore: toPercent(payload.averages?.geo_total_score),
      answerFirst: toPercent(payload.averages?.answer_first_score),
      citationReadiness: toPercent(payload.averages?.citation_readiness_score),
      entityCoverage: toPercent(payload.averages?.entity_coverage_score),
      freshness: toPercent(payload.averages?.freshness_score),
      structure: toPercent(payload.averages?.structure_score),
    },
    scoreDistribution: payload.score_distribution ?? [],
    intentsDistribution:
      payload.intents_distribution?.map((row) => ({
        intent: normalizeIntent(row.intent),
        count: row.count,
      })) ?? [],
  }))
}

export async function getGeoActionsSummary(projectId: string): Promise<ApiResponse<GeoActionsSummary>> {
  const response = await fetchJSON<RawGeoActionsSummaryResponse>(`/projects/${projectId}/geo/actions/summary`)
  return mapApiResponse(response, (payload) => ({
    projectId: payload.project_id,
    pendingGeoActions: payload.pending_geo_actions ?? 0,
    topGeoActionTypes: payload.top_geo_action_types ?? [],
  }))
}

export async function getGeoPages(
  projectId: string,
  params: GeoPageQueryParams = {},
): Promise<ApiResponse<GeoPageListResponse>> {
  const query: Record<string, string | number | boolean> = {
    limit: params.limit ?? 20,
    offset: params.offset ?? 0,
  }

  if (params.sort_by) {
    query.sort_by = params.sort_by
  }
  if (params.order) {
    query.order = params.order
  }
  if (params.intent && params.intent !== "all") {
    query.intent = params.intent
  }
  if (typeof params.min_score === "number") {
    query.min_score = params.min_score
  }

  const response = await fetchJSON<RawGeoPageListResponse>(`/projects/${projectId}/geo/pages`, query)
  return mapApiResponse(response, (payload) => ({
    items: (payload.items ?? []).map(normalizeGeoPage),
    total: payload.total ?? 0,
    limit: payload.limit ?? (query.limit as number),
    offset: payload.offset ?? (query.offset as number),
  }))
}

export async function getGeoPageDetail(
  projectId: string,
  pageId: string,
): Promise<ApiResponse<GeoPageDetail>> {
  const response = await fetchJSON<RawGeoPageDetailResponse>(`/projects/${projectId}/geo/pages/${pageId}`)
  return mapApiResponse(response, (payload) => {
    const topics =
      payload.nlp_signals?.topics
        ?.map((topic) => (typeof topic === "string" ? topic : topic.topic || ""))
        .filter(Boolean) ?? []
    const entities =
      payload.nlp_signals?.entities
        ?.map((entity) => (typeof entity === "string" ? entity : entity.text || ""))
        .filter(Boolean) ?? []

    return {
      ...normalizeGeoPage(payload),
      projectId: payload.project_id,
      topics,
      entities,
      entityCount: entities.length,
      quickWinReason: payload.quick_win_reason ?? undefined,
      geoActions: (payload.geo_actions ?? []).map(normalizeGeoAction),
      promptTest: payload.prompt_test
        ? {
            promptsTested: payload.prompt_test.prompts_tested,
            presenceScore: toPercent(payload.prompt_test.presence_score),
            factsReusedScore: toPercent(payload.prompt_test.facts_reused_score),
            attributionScore: toPercent(payload.prompt_test.attribution_score),
            geoVisibilityScore: toPercent(payload.prompt_test.geo_visibility_score),
            mock: Boolean(payload.prompt_test.mock),
          }
        : undefined,
    }
  })
}

export async function getGeoOpportunities(
  projectId: string,
  params?: { limit?: number; offset?: number },
): Promise<ApiResponse<GeoOpportunitiesResponse>> {
  const query: Record<string, string | number | boolean> = {
    limit: params?.limit ?? 20,
    offset: params?.offset ?? 0,
  }
  const response = await fetchJSON<RawGeoOpportunitiesResponse>(
    `/projects/${projectId}/geo/opportunities`,
    query,
  )
  return mapApiResponse(response, (payload) => ({
    items: (payload.items ?? []).map(
      (item): GeoOpportunity => ({
        pageId: item.page_id,
        url: item.url,
        intent: normalizeIntent(item.intent),
        geoTotalScore: toPercent(item.geo_total_score),
        seoScore: toPercent(item.seo_score),
        impressions: item.impressions ?? 0,
        opportunityScore: Number(item.opportunity_score ?? 0),
        recommendedFocus: item.recommended_focus ?? "",
        mainBlocker: item.main_blocker ?? undefined,
        topBlockers: item.top_blockers ?? [],
        geoActionsCount: item.geo_actions_count ?? 0,
        geoActionTypes: item.geo_action_types ?? [],
        quickWinReason: item.quick_win_reason ?? undefined,
        impact: mapOpportunityImpact(Number(item.opportunity_score ?? 0)),
      }),
    ),
    total: payload.total ?? 0,
    limit: payload.limit ?? (query.limit as number),
    offset: payload.offset ?? (query.offset as number),
  }))
}
