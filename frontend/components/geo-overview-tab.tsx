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
import { getGeoOpportunities, getGeoOverview, getGeoPages } from "@/lib/geo-api"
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

  const [loadingOverview, setLoadingOverview] = useState(true)
  const [loadingPages, setLoadingPages] = useState(true)
  const [loadingOpportunities, setLoadingOpportunities] = useState(true)
  const [error, setError] = useState<string | null>(null)

  const [intent, setIntent] = useState<"all" | PageIntent>("all")
  const [minScore, setMinScore] = useState(0)
  const [sortBy, setSortBy] = useState<"geo_total_score" | "updated_at">("geo_total_score")
  const [order, setOrder] = useState<"asc" | "desc">("asc")
  const [offset, setOffset] = useState(0)

  const [selectedPageId, setSelectedPageId] = useState<string | null>(null)
  const [detailOpen, setDetailOpen] = useState(false)

  const currentPage = Math.floor(offset / PAGE_SIZE) + 1
  const totalPages = Math.max(1, Math.ceil(pagesTotal / PAGE_SIZE))

  useEffect(() => {
    const loadOverview = async () => {
      setLoadingOverview(true)
      const response = await getGeoOverview(projectId)
      if (response.error || !response.data) {
        setError(response.error || "Failed to load GEO overview")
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
        setError(response.error || "Failed to load GEO pages")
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
      const response = await getGeoOpportunities(projectId, { limit: 20, offset: 0 })
      if (response.error || !response.data) {
        setError(response.error || "Failed to load GEO opportunities")
        setOpportunities([])
        setOpportunitiesTotal(0)
      } else {
        setOpportunities(response.data.items)
        setOpportunitiesTotal(response.data.total)
      }
      setLoadingOpportunities(false)
    }

    void loadOpportunities()
  }, [projectId])

  const scoreCards = useMemo(() => {
    const avg = overview?.averageScores
    return [
      {
        title: "GEO Total",
        score: avg?.geoTotalScore,
        icon: Target,
        tooltip: "Combined GEO score from all proxy signals.",
      },
      {
        title: "Answer-first",
        score: avg?.answerFirst,
        icon: Sparkles,
        tooltip: "How directly pages answer user questions.",
      },
      {
        title: "Citation readiness",
        score: avg?.citationReadiness,
        icon: Quote,
        tooltip: "Likelihood of being referenced through sources and factual structure.",
      },
      {
        title: "Entity coverage",
        score: avg?.entityCoverage,
        icon: Brain,
        tooltip: "Depth and quality of entities/topics detected in content.",
      },
      {
        title: "Freshness",
        score: avg?.freshness,
        icon: Workflow,
        tooltip: "Signal of recent and updated content.",
      },
      {
        title: "Structure",
        score: avg?.structure,
        icon: TextSearch,
        tooltip: "Structural quality for machine readability.",
      },
    ]
  }, [overview])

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
            <TabsTrigger value="overview">Overview</TabsTrigger>
            <TabsTrigger value="pages">Pages</TabsTrigger>
            <TabsTrigger value="opportunities">Opportunities</TabsTrigger>
          </TabsList>
          <Badge variant="outline">
            {overview?.pagesAnalyzed ?? 0} pages analyzed
          </Badge>
        </div>

        <TabsContent value="overview" className="space-y-6">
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

          <div className="grid grid-cols-1 gap-6 xl:grid-cols-3">
            <Card className="xl:col-span-2">
              <CardHeader>
                <CardTitle>GEO Score Breakdown</CardTitle>
                <CardDescription>
                  Average scores across the five GEO proxy dimensions. Hover each label for details.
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
                    No GEO data available
                  </div>
                )}
              </CardContent>
            </Card>

            <Card>
              <CardHeader>
                <CardTitle>Coverage</CardTitle>
                <CardDescription>Prompt test and recency indicators</CardDescription>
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
                      <p className="text-xs text-muted-foreground">Prompt test coverage</p>
                      <p className="text-2xl font-bold">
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

          <Card>
            <CardHeader>
              <CardTitle>Positioning note</CardTitle>
            </CardHeader>
            <CardContent>
              <p className="text-sm text-muted-foreground">
                GEO metrics are proxy indicators. They quantify structure and evidence quality, not guaranteed citations.
              </p>
            </CardContent>
          </Card>
        </TabsContent>

        <TabsContent value="pages" className="space-y-4">
          <Card>
            <CardHeader className="gap-4">
              <div>
                <CardTitle>GEO Pages</CardTitle>
                <CardDescription>Filter and inspect page-level GEO signals</CardDescription>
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
                    <SelectValue placeholder="Min score" />
                  </SelectTrigger>
                  <SelectContent>
                    <SelectItem value="0">Min score: 0</SelectItem>
                    <SelectItem value="20">Min score: 20</SelectItem>
                    <SelectItem value="40">Min score: 40</SelectItem>
                    <SelectItem value="60">Min score: 60</SelectItem>
                    <SelectItem value="80">Min score: 80</SelectItem>
                  </SelectContent>
                </Select>

                <Select value={sortBy} onValueChange={(value) => setSortBy(value as "geo_total_score" | "updated_at")}>
                  <SelectTrigger>
                    <SelectValue placeholder="Sort by" />
                  </SelectTrigger>
                  <SelectContent>
                    <SelectItem value="geo_total_score">Sort: GEO score</SelectItem>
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
                  title="No GEO pages found"
                  description="Run a crawl and NLP/GEO analysis first, or relax your filters."
                />
              ) : (
                <>
                  <div className="overflow-x-auto">
                    <table className="w-full text-sm">
                      <thead>
                        <tr className="border-b border-border text-left text-xs font-medium uppercase text-muted-foreground">
                          <th className="px-3 py-3">URL</th>
                          <th className="px-3 py-3">Intent</th>
                          <th className="px-3 py-3 text-center">GEO</th>
                          <th className="px-3 py-3 text-center">Answer</th>
                          <th className="px-3 py-3 text-center">Citation</th>
                          <th className="px-3 py-3 text-center">Entity</th>
                          <th className="px-3 py-3 text-center">Fresh</th>
                          <th className="px-3 py-3 text-center">Struct</th>
                          <th className="px-3 py-3 text-center">Detail</th>
                        </tr>
                      </thead>
                      <tbody>
                        {pages.map((row) => (
                          <tr
                            key={row.pageId}
                            className="border-b border-border transition-colors hover:bg-muted/40"
                          >
                            <td className="max-w-xs truncate px-3 py-3 font-mono text-xs" title={row.url}>
                              {row.url}
                            </td>
                            <td className="px-3 py-3">
                              <Badge variant="outline" className="text-xs">
                                {row.intent}
                              </Badge>
                            </td>
                            <td className={`px-3 py-3 text-center font-semibold ${scoreColor(row.geoTotalScore)}`}>
                              {row.geoTotalScore ?? "-"}
                            </td>
                            <td className="px-3 py-3 text-center">{row.answerFirst ?? "-"}</td>
                            <td className="px-3 py-3 text-center">{row.citationReadiness ?? "-"}</td>
                            <td className="px-3 py-3 text-center">{row.entityCoverage ?? "-"}</td>
                            <td className="px-3 py-3 text-center">{row.freshness ?? "-"}</td>
                            <td className="px-3 py-3 text-center">{row.structure ?? "-"}</td>
                            <td className="px-3 py-3 text-center">
                              <Button size="sm" variant="ghost" onClick={() => openDetail(row.pageId)}>
                                View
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
              <CardTitle>GEO Opportunities</CardTitle>
              <CardDescription>
                Quick wins where GEO is weak but business potential is higher.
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
                  title="No opportunities found"
                  description="Opportunity scoring requires GEO and SEO data overlap."
                />
              ) : (
                <>
                  <GeoOpportunitiesTable opportunities={opportunities} onViewDetail={openDetail} />
                  <p className="mt-3 text-xs text-muted-foreground">
                    Showing {opportunities.length} of {opportunitiesTotal} opportunities.
                  </p>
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
