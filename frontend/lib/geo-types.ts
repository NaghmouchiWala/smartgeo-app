export type PageIntent =
  | "product"
  | "category"
  | "guide"
  | "faq"
  | "support"
  | "blog"
  | "other"

export interface GeoScore {
  geoTotalScore?: number
  answerFirst?: number
  citationReadiness?: number
  entityCoverage?: number
  freshness?: number
  structure?: number
}

export interface GeoOverviewDistributionItem {
  range: string
  count: number
}

export interface GeoIntentDistributionItem {
  intent: PageIntent
  count: number
}

export interface GeoOverview {
  projectId: string
  pagesAnalyzed: number
  lastUpdated?: string
  promptTestCoverageRatio: number
  averageScores: GeoScore
  scoreDistribution: GeoOverviewDistributionItem[]
  intentsDistribution: GeoIntentDistributionItem[]
}

export interface GeoActionTypeCount {
  type: string
  count: number
}

export interface GeoActionsSummary {
  projectId: string
  pendingGeoActions: number
  topGeoActionTypes: GeoActionTypeCount[]
}

export interface GeoPageItem extends GeoScore {
  pageId: string
  url: string
  intent: PageIntent
  seoScore?: number
  impressions?: number
  mainBlocker?: string
  topBlockers: string[]
  recommendedFocus?: string
  geoActionsCount: number
  geoActionTypes: string[]
  updatedAt?: string
}

export interface GeoPageListResponse {
  items: GeoPageItem[]
  total: number
  limit: number
  offset: number
}

export interface PromptTestResult {
  promptsTested?: number
  presenceScore?: number
  factsReusedScore?: number
  attributionScore?: number
  geoVisibilityScore?: number
  mock?: boolean
}

export interface GeoPageDetail extends GeoPageItem {
  projectId: string
  promptTest?: PromptTestResult
  topics: string[]
  entities: string[]
  entityCount: number
  quickWinReason?: string
  geoActions: GeoActionSummary[]
}

export type OpportunityImpact = "high" | "medium" | "low"

export interface GeoActionSummary {
  id: string
  type: string
  status: "PROPOSED" | "APPROVED" | "REJECTED" | "APPLIED" | string
  rationale: string
  current?: unknown
  proposed?: unknown
  scoreKey?: string
  scoreValue?: number
}

export interface GeoOpportunity {
  pageId: string
  url: string
  intent: PageIntent
  geoTotalScore?: number
  seoScore?: number
  impressions: number
  opportunityScore: number
  recommendedFocus: string
  mainBlocker?: string
  topBlockers: string[]
  geoActionsCount: number
  geoActionTypes: string[]
  quickWinReason?: string
  impact: OpportunityImpact
}

export interface GeoOpportunitiesResponse {
  items: GeoOpportunity[]
  total: number
  limit: number
  offset: number
}

export interface GeoPageQueryParams {
  limit?: number
  offset?: number
  sort_by?: "geo_total_score" | "updated_at"
  order?: "asc" | "desc"
  intent?: PageIntent | "all"
  min_score?: number
}
