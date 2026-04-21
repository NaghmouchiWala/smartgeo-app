"use client"

import { useEffect, useMemo, useState } from "react"
import { Badge } from "@/components/ui/badge"
import { Button } from "@/components/ui/button"
import { Card, CardContent, CardDescription, CardHeader, CardTitle } from "@/components/ui/card"
import { Select, SelectContent, SelectItem, SelectTrigger, SelectValue } from "@/components/ui/select"
import { Skeleton } from "@/components/ui/skeleton"
import { Tabs, TabsContent, TabsList, TabsTrigger } from "@/components/ui/tabs"
import { AppEmptyState } from "@/components/empty-state"
import { GeoPageDetailDrawer } from "@/components/geo-page-detail"
import { GeoOpportunitiesTable } from "@/components/geo-opportunities-table"
import { GeoRadarChart } from "@/components/geo-radar-chart"
import { GeoScoreCard } from "@/components/geo-score-card"
import { formatActionType } from "@/lib/constants"
import { getGeoActionsSummary, getGeoOpportunities, getGeoOverview, getGeoPages } from "@/lib/geo-api"
import type { GeoOpportunity, GeoOverview, GeoPageItem, PageIntent } from "@/lib/geo-types"
import {
  AlertTriangle,
  Brain,
  ChevronLeft,
  ChevronRight,
  FileSearch,
  Quote,
  Sparkles,
  Target,
  TextSearch,
  Workflow,
} from "lucide-react"

type GeoView = "overview" | "pages" | "opportunities"

const PAGE_SIZE = 20

const INTENT_OPTIONS: Array<{ label: string; value: "all" | PageIntent }> = [
  { label: "All intents", value: "all" },
  { label: "Product", value: "product" },
  { label: "Category", value: "category" },
  { label: "Guide", value: "guide" },
  { label: "FAQ", value: "faq" },
  { label: "Support", value: "support" },
  { label: "Blog", value: "blog" },
  { label: "Other", value: "other" },
]

function scoreColor(score: number | undefined): string {
  if (score === undefined) {
    return "text-muted-foreground"
  }
  if (score >= 70) {
    return "text-green-600"
  }
  if (score >= 40) {
    return "text-amber-600"
  }
  return "text-destructive"
}

export function GeoOverviewTab({ projectId }: { projectId: string }) {
  const [activeView, setActiveView] = useState<GeoView>("overview")
  const [overview, setOverview] = useState<GeoOverview | null>(null)
  const [pages, setPages] = useState<GeoPageItem[]>([])
  const [pagesTotal, setPagesTotal] = useState(0)
  const [opportunities, setOpportunities] = useState<GeoOpportunity[]>([])
  const [opportunitiesTotal, setOpportunitiesTotal] = useState(0)
  const [geoActionsPending, setGeoActionsPending] = useState(0)
  const [geoActionTopTypes, setGeoActionTopTypes] = useState<Array<{ type: string; count: number }>>([])

  const [loadingOverview, setLoadingOverview] = useState(true)
  const [loadingPages, setLoadingPages] = useState(true)
  const [loadingOpportunities, setLoadingOpportunities] = useState(true)
  const [error, setError] = useState<string | null>(null)

  const [intent, setIntent] = useState<"all" | PageIntent>("all")
  const [minScore, setMinScore] = useState(0)
  const [sortBy, setSortBy] = useState<"geo_total_score" | "updated_at">("geo_total_score")
  const [order, setOrder] = useState<"asc" | "desc">("asc")
  const [offset, setOffset] = useState(0)
  const [opportunitiesOffset, setOpportunitiesOffset] = useState(0)

  const [selectedPageId, setSelectedPageId] = useState<string | null>(null)
  const [detailOpen, setDetailOpen] = useState(false)

  const currentPage = Math.floor(offset / PAGE_SIZE) + 1
  const totalPages = Math.max(1, Math.ceil(pagesTotal / PAGE_SIZE))
  const opportunitiesPage = Math.floor(opportunitiesOffset / PAGE_SIZE) + 1
  const opportunitiesPages = Math.max(1, Math.ceil(opportunitiesTotal / PAGE_SIZE))

  useEffect(() => {
    const loadOverview = async () => {
      setLoadingOverview(true)
      const response = await getGeoOverview(projectId)
      if (response.error || !response.data) {
        setError(response.error || "Failed to load AI visibility overview")
      } else {
        setOverview(response.data)
      }
      setLoadingOverview(false)
    }

    void loadOverview()
  }, [projectId])

  useEffect(() => {
    const loadPages = async () => {
      setLoadingPages(true)
      const response = await getGeoPages(projectId, {
        limit: PAGE_SIZE,
        offset,
        sort_by: sortBy,
        order,
        intent,
        min_score: minScore,
      })
      if (response.error || !response.data) {
        setError(response.error || "Failed to load page visibility data")
        setPages([])
        setPagesTotal(0)
      } else {
        setPages(response.data.items)
        setPagesTotal(response.data.total)
      }
      setLoadingPages(false)
    }

    void loadPages()
  }, [projectId, offset, sortBy, order, intent, minScore])

  useEffect(() => {
    const loadOpportunities = async () => {
      setLoadingOpportunities(true)
      const response = await getGeoOpportunities(projectId, { limit: PAGE_SIZE, offset: opportunitiesOffset })
      if (response.error || !response.data) {
        setError(response.error || "Failed to load visibility opportunities")
        setOpportunities([])
        setOpportunitiesTotal(0)
      } else {
        setOpportunities(response.data.items)
        setOpportunitiesTotal(response.data.total)
      }
      setLoadingOpportunities(false)
    }

    void loadOpportunities()
  }, [projectId, opportunitiesOffset])

  useEffect(() => {
    const loadGeoActionsSummary = async () => {
      const response = await getGeoActionsSummary(projectId)
      if (response.error || !response.data) {
        setGeoActionsPending(0)
        setGeoActionTopTypes([])
        return
      }
      setGeoActionsPending(response.data.pendingGeoActions)
      setGeoActionTopTypes(response.data.topGeoActionTypes)
    }

    void loadGeoActionsSummary()
  }, [projectId])

  const scoreCards = useMemo(() => {
    const avg = overview?.averageScores
    return [
      {
        title: "AI Visibility Score",
        score: avg?.geoTotalScore,
        icon: Target,
        tooltip: "Overall visibility potential in AI-powered search experiences.",
      },
      {
        title: "Direct Answer Quality",
        score: avg?.answerFirst,
        icon: Sparkles,
        tooltip: "How clearly your pages answer questions at first glance.",
      },
      {
        title: "AI Citation Potential",
        score: avg?.citationReadiness,
        icon: Quote,
        tooltip: "Likelihood of being referenced based on sources and factual structure.",
      },
      {
        title: "Topical Authority",
        score: avg?.entityCoverage,
        icon: Brain,
        tooltip: "Depth and coverage of key entities and concepts in your content.",
      },
      {
        title: "Content Freshness",
        score: avg?.freshness,
        icon: Workflow,
        tooltip: "Recency and update signals across your pages.",
      },
      {
        title: "Content Clarity",
        score: avg?.structure,
        icon: TextSearch,
        tooltip: "Readability and structure quality for AI and search engines.",
      },
    ]
  }, [overview])

  const topBlockers = useMemo(() => {
    const avg = overview?.averageScores
    if (!avg) return []
    return [
      { label: "Direct Answer Quality", score: avg.answerFirst },
      { label: "AI Citation Potential", score: avg.citationReadiness },
      { label: "Topical Authority", score: avg.entityCoverage },
      { label: "Content Freshness", score: avg.freshness },
      { label: "Content Clarity", score: avg.structure },
    ]
      .filter((item) => typeof item.score === "number")
      .sort((a, b) => (a.score ?? 101) - (b.score ?? 101))
      .slice(0, 2)
  }, [overview])

  const hasGeoData = (overview?.pagesAnalyzed ?? 0) > 0

  const openDetail = (pageId: string) => {
    setSelectedPageId(pageId)
    setDetailOpen(true)
  }

  if (error && !overview && !loadingOverview) {
    return (
      <div className="p-6">
        <Card className="border-destructive/40">
          <CardContent className="p-6">
            <div className="flex items-center gap-3 text-destructive">
              <AlertTriangle className="h-5 w-5" />
              <p className="font-medium">{error}</p>
            </div>
          </CardContent>
        </Card>
      </div>
    )
  }

  return (
    <div className="space-y-6 p-6">
      <Tabs value={activeView} onValueChange={(value) => setActiveView(value as GeoView)}>
        <div className="flex flex-wrap items-center justify-between gap-3">
          <TabsList>
            <TabsTrigger value="overview">Summary</TabsTrigger>
            <TabsTrigger value="pages">Page Scores</TabsTrigger>
            <TabsTrigger value="opportunities">Quick Wins</TabsTrigger>
          </TabsList>
          <Badge variant="outline">
            {overview?.pagesAnalyzed ?? 0} pages scored
          </Badge>
        </div>

        <TabsContent value="overview" className="space-y-6">
          {!loadingOverview && !hasGeoData ? (
            <AppEmptyState
              icon={Sparkles}
              title="AI visibility needs a deep scan"
              description="Quick scans skip GEO scoring and prompt tests. Run a deep scan to generate AI visibility metrics and GEO recommendations."
            />
          ) : null}

          {!loadingOverview && hasGeoData && topBlockers.length > 0 ? (
            <Card className="border-amber-200 bg-amber-50/40 dark:border-amber-900 dark:bg-amber-950/20">
              <CardHeader className="pb-2">
                <CardTitle className="text-base">Top blockers to fix first</CardTitle>
                <CardDescription>
                  Improving these two areas usually raises your AI Visibility Score fastest.
                </CardDescription>
              </CardHeader>
              <CardContent className="flex flex-wrap gap-2">
                {topBlockers.map((blocker) => (
                  <Badge key={blocker.label} variant="secondary" className="text-xs">
                    {blocker.label}: {Math.round(blocker.score ?? 0)}/100
                  </Badge>
                ))}
              </CardContent>
            </Card>
          ) : null}

          {hasGeoData ? (
          <Card>
            <CardHeader className="pb-2">
              <CardTitle className="text-base">GEO Actions Bridge</CardTitle>
              <CardDescription>
                Actions generated from low AI visibility scores and ready in Recommendations.
              </CardDescription>
            </CardHeader>
            <CardContent className="space-y-2">
              <p className="text-sm">
                Pending GEO actions:{" "}
                <span className="font-data tabular-nums font-semibold">{geoActionsPending}</span>
              </p>
              <div className="flex flex-wrap gap-2">
                {geoActionTopTypes.length === 0 ? (
                  <Badge variant="outline" className="text-xs">No GEO actions pending</Badge>
                ) : (
                  geoActionTopTypes.map((item) => (
                    <Badge key={item.type} variant="secondary" className="text-xs">
                      {formatActionType(item.type)} · {item.count}
                    </Badge>
                  ))
                )}
              </div>
            </CardContent>
          </Card>
          ) : null}

          {hasGeoData ? (
          <div className="grid grid-cols-1 gap-4 sm:grid-cols-2 xl:grid-cols-3">
            {loadingOverview
              ? Array.from({ length: 6 }, (_, index) => (
                  <Card key={index}>
                    <CardHeader>
                      <Skeleton className="h-4 w-24" />
                    </CardHeader>
                    <CardContent>
                      <Skeleton className="h-8 w-16" />
                    </CardContent>
                  </Card>
                ))
              : scoreCards.map((item) => (
                  <GeoScoreCard
                    key={item.title}
                    title={item.title}
                    score={item.score}
                    icon={item.icon}
                    tooltip={item.tooltip}
                  />
                ))}
          </div>
          ) : null}

          {hasGeoData ? (
          <div className="grid grid-cols-1 gap-6 xl:grid-cols-3">
            <Card className="xl:col-span-2">
              <CardHeader>
                <CardTitle>AI Visibility Drivers</CardTitle>
                <CardDescription>
                  What impacts your visibility in AI-powered search.
                </CardDescription>
              </CardHeader>
              <CardContent>
                {loadingOverview ? (
                  <div className="space-y-4">
                    {Array.from({ length: 5 }, (_, index) => (
                      <div key={index} className="space-y-1.5">
                        <Skeleton className="h-4 w-32" />
                        <Skeleton className="h-2.5 w-full" />
                      </div>
                    ))}
                  </div>
                ) : overview?.averageScores ? (
                  <GeoRadarChart scores={overview.averageScores} />
                ) : (
                  <div className="flex h-48 items-center justify-center text-muted-foreground">
                    No AI visibility data available
                  </div>
                )}
              </CardContent>
            </Card>

            <Card>
              <CardHeader>
                <CardTitle>Coverage Snapshot</CardTitle>
                <CardDescription>Proxy coverage and recency indicators</CardDescription>
              </CardHeader>
              <CardContent className="space-y-4">
                {loadingOverview ? (
                  <>
                    <Skeleton className="h-14 w-full" />
                    <Skeleton className="h-14 w-full" />
                  </>
                ) : (
                  <>
                    <div className="rounded-lg border p-4">
                      <p className="text-xs text-muted-foreground">AI response coverage</p>
                      <p className="text-2xl font-bold font-data">
                        {Math.round((overview?.promptTestCoverageRatio ?? 0) * 100)}%
                      </p>
                    </div>
                    <div className="rounded-lg border p-4">
                      <p className="text-xs text-muted-foreground">Last updated</p>
                      <p className="text-sm font-medium">
                        {overview?.lastUpdated
                          ? new Date(overview.lastUpdated).toLocaleString()
                          : "Not available"}
                      </p>
                    </div>
                  </>
                )}
              </CardContent>
            </Card>
          </div>
          ) : null}

          {hasGeoData ? (
          <Card>
            <CardHeader>
              <CardTitle>Important context</CardTitle>
            </CardHeader>
            <CardContent>
              <p className="text-sm text-muted-foreground">
                AI visibility metrics are proxy indicators based on observable content signals. They guide optimization but do not guarantee citations.
              </p>
            </CardContent>
          </Card>
          ) : null}
        </TabsContent>

        <TabsContent value="pages" className="space-y-4">
          <Card>
            <CardHeader className="gap-4">
              <div>
                <CardTitle>AI Visibility by Page</CardTitle>
                <CardDescription>Filter and inspect page-level visibility signals</CardDescription>
              </div>
              <div className="grid grid-cols-1 gap-3 md:grid-cols-4">
                <Select
                  value={intent}
                  onValueChange={(value) => {
                    setIntent(value as "all" | PageIntent)
                    setOffset(0)
                  }}
                >
                  <SelectTrigger>
                    <SelectValue placeholder="Intent" />
                  </SelectTrigger>
                  <SelectContent>
                    {INTENT_OPTIONS.map((option) => (
                      <SelectItem key={option.value} value={option.value}>
                        {option.label}
                      </SelectItem>
                    ))}
                  </SelectContent>
                </Select>

                <Select
                  value={String(minScore)}
                  onValueChange={(value) => {
                    setMinScore(Number(value))
                    setOffset(0)
                  }}
                >
                  <SelectTrigger>
                    <SelectValue placeholder="Min visibility score" />
                  </SelectTrigger>
                  <SelectContent>
                    <SelectItem value="0">Min visibility: 0</SelectItem>
                    <SelectItem value="20">Min visibility: 20</SelectItem>
                    <SelectItem value="40">Min visibility: 40</SelectItem>
                    <SelectItem value="60">Min visibility: 60</SelectItem>
                    <SelectItem value="80">Min visibility: 80</SelectItem>
                  </SelectContent>
                </Select>

                <Select value={sortBy} onValueChange={(value) => setSortBy(value as "geo_total_score" | "updated_at")}>
                  <SelectTrigger>
                    <SelectValue placeholder="Sort by" />
                  </SelectTrigger>
                  <SelectContent>
                    <SelectItem value="geo_total_score">Sort: AI visibility score</SelectItem>
                    <SelectItem value="updated_at">Sort: Updated at</SelectItem>
                  </SelectContent>
                </Select>

                <Select value={order} onValueChange={(value) => setOrder(value as "asc" | "desc")}>
                  <SelectTrigger>
                    <SelectValue placeholder="Order" />
                  </SelectTrigger>
                  <SelectContent>
                    <SelectItem value="asc">Order: Ascending</SelectItem>
                    <SelectItem value="desc">Order: Descending</SelectItem>
                  </SelectContent>
                </Select>
              </div>
            </CardHeader>
            <CardContent>
              {loadingPages ? (
                <div className="space-y-2">
                  {Array.from({ length: 8 }, (_, index) => (
                    <Skeleton key={index} className="h-10 w-full" />
                  ))}
                </div>
              ) : pages.length === 0 ? (
                <AppEmptyState
                  icon={FileSearch}
                  title="No page visibility data found"
                  description="Run a scan and analysis first, or relax your filters."
                />
              ) : (
                <>
                  <div className="overflow-x-auto">
                    <table className="w-full text-sm">
                      <thead>
                        <tr className="border-b border-border text-left text-xs font-medium uppercase text-muted-foreground">
                          <th className="px-3 py-3">URL</th>
                          <th className="px-3 py-3 text-center">AI Visibility</th>
                          <th className="px-3 py-3 text-center">SEO</th>
                          <th className="px-3 py-3">Recommended next move</th>
                          <th className="px-3 py-3 text-center">Actions</th>
                          <th className="px-3 py-3 text-center">Details</th>
                        </tr>
                      </thead>
                      <tbody>
                        {pages.map((row) => (
                          <tr
                            key={row.pageId}
                            className="border-b border-border transition-colors hover:bg-muted/40"
                          >
                            <td className="max-w-sm px-3 py-3" title={row.url}>
                              <div className="space-y-1">
                                <p className="truncate font-mono text-xs">{row.url}</p>
                                <div className="flex flex-wrap gap-2">
                                  <Badge variant="outline" className="text-xs">
                                    {row.intent}
                                  </Badge>
                                  {row.topBlockers.length > 0 ? (
                                    <Badge variant="secondary" className="text-xs">
                                      {row.topBlockers[0]}
                                    </Badge>
                                  ) : null}
                                </div>
                              </div>
                            </td>
                            <td className={`px-3 py-3 text-center font-semibold ${scoreColor(row.geoTotalScore)}`}>
                              {row.geoTotalScore ?? "-"}
                            </td>
                            <td className="px-3 py-3 text-center text-muted-foreground">
                              {typeof row.seoScore === "number" ? Math.round(row.seoScore) : "-"}
                            </td>
                            <td className="max-w-sm px-3 py-3">
                              <div className="space-y-1">
                                <p className="line-clamp-2 text-xs text-foreground/85">
                                  {row.recommendedFocus || "No recommended next move available"}
                                </p>
                                {row.mainBlocker ? (
                                  <p className="text-[11px] text-muted-foreground">
                                    Main blocker: <span className="font-medium text-foreground/80">{row.mainBlocker}</span>
                                  </p>
                                ) : null}
                                {row.geoActionTypes.length > 0 ? (
                                  <p className="line-clamp-1 text-[11px] text-muted-foreground">
                                    Linked: {row.geoActionTypes.map((type) => formatActionType(type)).join(", ")}
                                  </p>
                                ) : null}
                              </div>
                            </td>
                            <td className="px-3 py-3 text-center">
                              {row.geoActionsCount > 0 ? (
                                <Badge variant="secondary" className="text-xs">
                                  {row.geoActionsCount}
                                </Badge>
                              ) : (
                                <span className="text-xs text-muted-foreground">0</span>
                              )}
                            </td>
                            <td className="px-3 py-3 text-center">
                              <Button size="sm" variant="ghost" onClick={() => openDetail(row.pageId)}>
                                Open
                              </Button>
                            </td>
                          </tr>
                        ))}
                      </tbody>
                    </table>
                  </div>

                  <div className="mt-4 flex items-center justify-between">
                    <p className="text-xs text-muted-foreground">
                      Page {currentPage} of {totalPages} ({pagesTotal} total)
                    </p>
                    <div className="flex gap-2">
                      <Button
                        variant="outline"
                        size="sm"
                        disabled={offset <= 0}
                        onClick={() => setOffset(Math.max(0, offset - PAGE_SIZE))}
                      >
                        <ChevronLeft className="h-4 w-4" />
                      </Button>
                      <Button
                        variant="outline"
                        size="sm"
                        disabled={offset + PAGE_SIZE >= pagesTotal}
                        onClick={() => setOffset(offset + PAGE_SIZE)}
                      >
                        <ChevronRight className="h-4 w-4" />
                      </Button>
                    </div>
                  </div>
                </>
              )}
            </CardContent>
          </Card>
        </TabsContent>

        <TabsContent value="opportunities">
          <Card>
            <CardHeader>
              <CardTitle>AI Visibility Opportunities</CardTitle>
              <CardDescription>
                Quick wins where AI visibility is weak but business upside is strong.
              </CardDescription>
            </CardHeader>
            <CardContent>
              {loadingOpportunities ? (
                <div className="space-y-2">
                  {Array.from({ length: 6 }, (_, index) => (
                    <Skeleton key={index} className="h-10 w-full" />
                  ))}
                </div>
              ) : opportunities.length === 0 ? (
                <AppEmptyState
                  icon={Sparkles}
                  title="No visibility opportunities found"
                  description="Opportunity scoring requires both SEO and AI visibility data."
                />
              ) : (
                <>
                  <GeoOpportunitiesTable opportunities={opportunities} onViewDetail={openDetail} />
                  <div className="mt-4 flex items-center justify-between">
                    <p className="text-xs text-muted-foreground">
                      Page {opportunitiesPage} of {opportunitiesPages} ({opportunitiesTotal} total opportunities)
                    </p>
                    <div className="flex gap-2">
                      <Button
                        variant="outline"
                        size="sm"
                        disabled={opportunitiesOffset <= 0}
                        onClick={() => setOpportunitiesOffset(Math.max(0, opportunitiesOffset - PAGE_SIZE))}
                      >
                        <ChevronLeft className="h-4 w-4" />
                      </Button>
                      <Button
                        variant="outline"
                        size="sm"
                        disabled={opportunitiesOffset + PAGE_SIZE >= opportunitiesTotal}
                        onClick={() => setOpportunitiesOffset(opportunitiesOffset + PAGE_SIZE)}
                      >
                        <ChevronRight className="h-4 w-4" />
                      </Button>
                    </div>
                  </div>
                </>
              )}
            </CardContent>
          </Card>
        </TabsContent>
      </Tabs>

      <GeoPageDetailDrawer
        projectId={projectId}
        pageId={selectedPageId}
        isOpen={detailOpen}
        onClose={() => setDetailOpen(false)}
      />
    </div>
  )
}
