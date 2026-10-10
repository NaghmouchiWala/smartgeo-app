"use client"

import { useEffect, useMemo, useState } from "react"
import { Badge } from "@/components/ui/badge"
import { Button } from "@/components/ui/button"
import { Card, CardContent, CardDescription, CardHeader, CardTitle } from "@/components/ui/card"
import { Skeleton } from "@/components/ui/skeleton"
import { fetchJSON } from "@/lib/api-client"
import { AlertCircle, Eye, Loader2, RefreshCcw, Search, Sparkles } from "lucide-react"

export interface SearchVisibilityTopHit {
  page_id: string
  url: string
  query: string
  position: number
}

export interface SearchVisibilityRankingDomain {
  domain: string
  appearances: number
  total_queries: number
  avg_position: number
  sample_queries: string[]
}

export interface SearchVisibilitySerpFeatures {
  total_queries?: number
  featured_snippet_queries?: number
  people_also_ask_queries?: number
  related_searches_queries?: number
}

export interface SearchVisibilitySummary {
  pages_in_top_20?: number
  pages_in_top_3?: number
  best_position?: number | null
  best_query?: string | null
  best_url?: string | null
  queries_checked?: number
  pages_analyzed?: number
}

export interface SearchVisibilityState {
  enabled: boolean
  status: "disabled" | "not_available" | "generating" | "ready" | "stale" | "failed"
  provider: string
  can_refresh: boolean
  error?: string | null
  data_as_of?: string | null
  updated_at?: string | null
  refresh_available_at?: string | null
  summary?: SearchVisibilitySummary
  top_hits?: SearchVisibilityTopHit[]
  ranking_domains?: SearchVisibilityRankingDomain[]
  serp_features?: SearchVisibilitySerpFeatures
  gsc_connected?: boolean
}

type Props = {
  loading: boolean
  projectId: string
  snapshot: SearchVisibilityState | null
}

function formatDate(value?: string | null): string {
  if (!value) return "--"
  const parsed = new Date(value)
  if (Number.isNaN(parsed.getTime())) return value
  return parsed.toLocaleDateString(undefined, { month: "short", day: "numeric", year: "numeric" })
}

export function SearchVisibilitySummaryCard({ loading, projectId, snapshot }: Props) {
  const [refreshing, setRefreshing] = useState(false)
  const [liveSnapshot, setLiveSnapshot] = useState<SearchVisibilityState | null>(snapshot)

  useEffect(() => {
    setLiveSnapshot(snapshot)
  }, [snapshot])

  const currentSnapshot = liveSnapshot ?? snapshot
  const summary = currentSnapshot?.summary ?? {}
  const topHits = currentSnapshot?.top_hits ?? []
  const rankingDomains = currentSnapshot?.ranking_domains ?? []
  const serpFeatures = currentSnapshot?.serp_features ?? {}

  useEffect(() => {
    if (loading || currentSnapshot?.status !== "generating") {
      return
    }
    let cancelled = false
    const refreshSummary = async () => {
      const res = await fetchJSON<SearchVisibilityState>(`/projects/${projectId}/search-visibility/summary`, undefined, {
        timeoutMs: 30_000,
      })
      if (!cancelled && !res.error && res.data) {
        setLiveSnapshot(res.data)
      }
    }
    const timer = window.setInterval(() => {
      void refreshSummary()
    }, 4000)
    return () => window.clearInterval(timer)
  }, [currentSnapshot?.status, loading, projectId])

  const headerMeta = useMemo(() => {
    const pieces = ["Where your pages appear in Google"]
    if (currentSnapshot?.data_as_of) {
      pieces.push(`Data through ${formatDate(currentSnapshot.data_as_of)}`)
    }
    return pieces.join(" · ")
  }, [currentSnapshot?.data_as_of])

  const handleRefresh = async () => {
    try {
      setRefreshing(true)
      const res = await fetchJSON<{ status: string; snapshot?: SearchVisibilityState }>(`/projects/${projectId}/search-visibility/refresh`, undefined, {
        method: "POST",
        timeoutMs: 120_000,
      })
      if (!res.error && res.data?.snapshot) {
        setLiveSnapshot(res.data.snapshot)
      }
    } finally {
      setRefreshing(false)
    }
  }

  if (!loading && (!currentSnapshot || !currentSnapshot.enabled)) {
    return null
  }

  return (
    <Card className="border-primary/15 bg-gradient-to-br from-background via-primary/5 to-background">
      <CardHeader className="pb-3">
        <div className="flex flex-col gap-3 sm:flex-row sm:items-start sm:justify-between">
          <div>
            <div className="flex items-center gap-2">
              <CardTitle className="text-base">Google Visibility</CardTitle>
              {currentSnapshot?.status === "stale" ? <Badge variant="outline">Stale</Badge> : null}
              {currentSnapshot?.status === "generating" ? <Badge variant="secondary">Generating</Badge> : null}
            </div>
            <CardDescription>{headerMeta}</CardDescription>
          </div>
          {!loading && currentSnapshot?.can_refresh ? (
            <Button variant="outline" size="sm" onClick={handleRefresh} disabled={refreshing}>
              {refreshing ? <Loader2 className="mr-2 h-4 w-4 animate-spin" /> : <RefreshCcw className="mr-2 h-4 w-4" />}
              Refresh data
            </Button>
          ) : null}
        </div>
      </CardHeader>

      <CardContent className="space-y-4">
        {loading ? (
          <div className="grid gap-4 md:grid-cols-4">
            {[...Array(4)].map((_, index) => (
              <Skeleton key={index} className="h-24 w-full rounded-xl" />
            ))}
          </div>
        ) : currentSnapshot?.status === "not_available" ? (
          <div className="rounded-xl border border-dashed border-border bg-background/70 p-5">
            <div className="flex flex-col gap-3 sm:flex-row sm:items-center sm:justify-between">
              <div className="space-y-1">
                <p className="text-sm font-medium text-foreground">No Google visibility data yet</p>
                <p className="text-sm text-muted-foreground">
                  Check where your most important pages already appear in Google and save the result for the next 7 days.
                </p>
              </div>
              <Button onClick={handleRefresh} disabled={refreshing}>
                {refreshing ? <Loader2 className="mr-2 h-4 w-4 animate-spin" /> : <Search className="mr-2 h-4 w-4" />}
                Check visibility
              </Button>
            </div>
          </div>
        ) : currentSnapshot?.status === "generating" ? (
          <div className="rounded-xl border border-primary/20 bg-primary/5 p-5">
            <div className="flex items-start gap-3">
              <Loader2 className="mt-0.5 h-5 w-5 animate-spin text-primary" />
              <div className="space-y-1">
                <p className="text-sm font-medium text-foreground">Checking your Google visibility</p>
                <p className="text-sm text-muted-foreground">
                  SmartGEO is checking a limited set of page topics and will update this card automatically when the results are ready.
                </p>
              </div>
            </div>
          </div>
        ) : currentSnapshot?.status === "failed" ? (
          <div className="rounded-xl border border-destructive/20 bg-destructive/5 p-5">
            <div className="flex flex-col gap-3 sm:flex-row sm:items-center sm:justify-between">
              <div className="flex items-start gap-3">
                <AlertCircle className="mt-0.5 h-5 w-5 text-destructive" />
                <div className="space-y-1">
                  <p className="text-sm font-medium text-foreground">Google visibility check failed</p>
                  <p className="text-sm text-muted-foreground">{currentSnapshot.error || "Serper did not return a usable snapshot."}</p>
                </div>
              </div>
              <Button variant="outline" onClick={handleRefresh} disabled={refreshing || !currentSnapshot.can_refresh}>
                {refreshing ? <Loader2 className="mr-2 h-4 w-4 animate-spin" /> : <RefreshCcw className="mr-2 h-4 w-4" />}
                Retry
              </Button>
            </div>
          </div>
        ) : (
          <>
            {currentSnapshot?.error ? (
              <div className="rounded-xl border tone-warn px-4 py-3 text-sm">
                {currentSnapshot.error}
              </div>
            ) : null}
            <div className="grid gap-4 md:grid-cols-4">
              <div className="rounded-xl border border-border/60 bg-background/70 p-4">
                <div className="flex items-center justify-between">
                  <p className="text-xs uppercase tracking-wide text-muted-foreground">Pages in top 20</p>
                  <Eye className="h-4 w-4 text-primary" />
                </div>
                <p className="mt-3 text-3xl font-bold font-data tabular">{summary.pages_in_top_20 ?? 0}</p>
              </div>
              <div className="rounded-xl border border-border/60 bg-background/70 p-4">
                <div className="flex items-center justify-between">
                  <p className="text-xs uppercase tracking-wide text-muted-foreground">Pages in top 3</p>
                  <Sparkles className="h-4 w-4 text-primary" />
                </div>
                <p className="mt-3 text-3xl font-bold font-data tabular">{summary.pages_in_top_3 ?? 0}</p>
              </div>
              <div className="rounded-xl border border-border/60 bg-background/70 p-4">
                <p className="text-xs uppercase tracking-wide text-muted-foreground">Best ranking</p>
                <p className="mt-3 text-3xl font-bold font-data tabular">
                  {typeof summary.best_position === "number" ? `#${summary.best_position}` : "--"}
                </p>
                <p className="mt-1 text-xs text-muted-foreground line-clamp-1">{summary.best_query || "No ranking captured yet"}</p>
              </div>
              <div className="rounded-xl border border-border/60 bg-background/70 p-4">
                <p className="text-xs uppercase tracking-wide text-muted-foreground">Queries checked</p>
                <p className="mt-3 text-3xl font-bold font-data tabular">{summary.queries_checked ?? 0}</p>
                <p className="mt-1 text-xs text-muted-foreground">{summary.pages_analyzed ?? 0} pages analyzed</p>
              </div>
            </div>

            <div className="grid min-w-0 gap-4 lg:grid-cols-[1.45fr,1fr,1fr]">
              <div className="min-w-0 rounded-xl border border-border/60 bg-background/70 p-4">
                <p className="text-sm font-medium text-foreground">Top search wins</p>
                <div className="mt-3 space-y-3">
                  {topHits.length > 0 ? (
                    topHits.map((hit) => (
                      <div key={`${hit.page_id}-${hit.query}`} className="flex min-w-0 items-start justify-between gap-3 rounded-lg border border-border/50 bg-background/80 px-3 py-2">
                        <div className="min-w-0">
                          <p className="line-clamp-2 text-sm font-medium sm:truncate">{hit.query}</p>
                          <p className="break-all text-xs text-muted-foreground sm:truncate">{hit.url.replace(/^https?:\/\//, "")}</p>
                        </div>
                        <Badge variant="secondary" className="shrink-0 font-data">
                          #{hit.position}
                        </Badge>
                      </div>
                    ))
                  ) : (
                    <p className="text-sm text-muted-foreground">Your pages were not found in the top checked Google results yet.</p>
                  )}
                </div>
              </div>

              <div className="min-w-0 rounded-xl border border-border/60 bg-background/70 p-4">
                <p className="text-sm font-medium text-foreground">Sites appearing on your topics</p>
                <div className="mt-3 space-y-3">
                  {rankingDomains.length > 0 ? (
                    rankingDomains.map((domain) => (
                      <div
                        key={domain.domain}
                        className="rounded-lg border border-border/50 bg-background/80 px-3 py-2"
                      >
                        <div className="flex items-start justify-between gap-3">
                          <div className="min-w-0">
                            <p className="truncate text-sm font-medium">{domain.domain}</p>
                            <p className="text-xs text-muted-foreground">
                              {domain.appearances}/{domain.total_queries} tracked topics
                            </p>
                          </div>
                          <Badge variant="secondary" className="shrink-0 font-data">
                            Avg #{domain.avg_position.toFixed(1)}
                          </Badge>
                        </div>
                        <p className="mt-2 text-xs text-muted-foreground line-clamp-2">
                          {domain.sample_queries.join(" · ")}
                        </p>
                      </div>
                    ))
                  ) : (
                    <p className="text-sm text-muted-foreground">
                      No recurring outside sites were found across your tracked topics yet.
                    </p>
                  )}
                </div>
              </div>

              <div className="min-w-0 space-y-4">
                <div className="rounded-xl border border-border/60 bg-background/70 p-4">
                  <p className="text-sm font-medium text-foreground">Search result signals</p>
                  <div className="mt-3 space-y-3">
                    <div className="flex items-center justify-between rounded-lg border border-border/50 bg-background/80 px-3 py-2">
                      <div>
                        <p className="text-sm font-medium">Featured snippets</p>
                        <p className="text-xs text-muted-foreground">Searches where Google shows a direct answer at the top</p>
                      </div>
                      <Badge variant="secondary" className="font-data">
                        {serpFeatures.featured_snippet_queries ?? 0}
                      </Badge>
                    </div>
                    <div className="flex items-center justify-between rounded-lg border border-border/50 bg-background/80 px-3 py-2">
                      <div>
                        <p className="text-sm font-medium">People also ask</p>
                        <p className="text-xs text-muted-foreground">Searches where Google shows follow-up questions</p>
                      </div>
                      <Badge variant="secondary" className="font-data">
                        {serpFeatures.people_also_ask_queries ?? 0}
                      </Badge>
                    </div>
                    <div className="flex items-center justify-between rounded-lg border border-border/50 bg-background/80 px-3 py-2">
                      <div>
                        <p className="text-sm font-medium">Related searches</p>
                        <p className="text-xs text-muted-foreground">Searches where Google suggests nearby topics</p>
                      </div>
                      <Badge variant="secondary" className="font-data">
                        {serpFeatures.related_searches_queries ?? 0}
                      </Badge>
                    </div>
                  </div>
                </div>

                {!currentSnapshot?.gsc_connected ? (
                  <div className="rounded-xl border border-primary/20 bg-primary/5 p-4">
                    <p className="text-sm font-medium text-foreground">Unlock measured impact with Google Search Console</p>
                    <p className="mt-2 text-sm text-muted-foreground">
                      This view shows where your pages appear in Google. Connect GSC to unlock real clicks, impressions, and measured impact tracking.
                    </p>
                  </div>
                ) : (
                  <div className="rounded-xl border border-[var(--ok-line)] bg-[var(--ok-bg)] p-4">
                    <p className="text-sm font-medium text-foreground">Google Search Console connected</p>
                    <p className="mt-2 text-sm text-muted-foreground">
                      Real clicks and impressions are available from Google Search Console for this project.
                    </p>
                  </div>
                )}
              </div>
            </div>
          </>
        )}
      </CardContent>
    </Card>
  )
}




