"use client"

import { useEffect, useState } from "react"
import { getGeoPageDetail } from "@/lib/geo-api"
import type { GeoPageDetail } from "@/lib/geo-types"
import {
  Sheet,
  SheetContent,
  SheetDescription,
  SheetHeader,
  SheetTitle,
} from "@/components/ui/sheet"
import { Badge } from "@/components/ui/badge"
import { Skeleton } from "@/components/ui/skeleton"
import { Alert, AlertDescription } from "@/components/ui/alert"
import { Button } from "@/components/ui/button"
import { AlertTriangle, ExternalLink } from "lucide-react"

interface GeoPageDetailDrawerProps {
  projectId: string
  pageId: string | null
  isOpen: boolean
  onClose: () => void
}

function getScoreColor(score: number | undefined): string {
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

function ScoreItem({ label, value }: { label: string; value: number | undefined }) {
  return (
    <div className="flex items-center justify-between border-b border-border py-2">
      <span className="text-sm text-muted-foreground">{label}</span>
      <span className={`text-sm font-semibold ${getScoreColor(value)}`}>
        {typeof value === "number" ? Math.round(value) : "-"}
      </span>
    </div>
  )
}

export function GeoPageDetailDrawer({ projectId, pageId, isOpen, onClose }: GeoPageDetailDrawerProps) {
  const [page, setPage] = useState<GeoPageDetail | null>(null)
  const [loading, setLoading] = useState(false)
  const [error, setError] = useState<string | null>(null)

  useEffect(() => {
    if (!isOpen || !pageId) {
      setPage(null)
      setError(null)
      return
    }

    const loadDetail = async () => {
      setLoading(true)
      setError(null)
      const response = await getGeoPageDetail(projectId, pageId)
      if (response.error || !response.data) {
        setError(response.error || "Failed to load GEO page detail")
        setLoading(false)
        return
      }
      setPage(response.data)
      setLoading(false)
    }

    void loadDetail()
  }, [isOpen, pageId, projectId])

  return (
    <Sheet open={isOpen} onOpenChange={onClose}>
      <SheetContent className="w-full overflow-y-auto sm:max-w-lg">
        <SheetHeader>
          <SheetTitle>GEO Page Detail</SheetTitle>
          <SheetDescription>Proxy metrics for generative engine optimization</SheetDescription>
        </SheetHeader>

        {loading ? (
          <div className="mt-6 space-y-4">
            <Skeleton className="h-6 w-full" />
            <Skeleton className="h-24 w-full" />
            <Skeleton className="h-36 w-full" />
          </div>
        ) : null}

        {error ? (
          <Alert variant="destructive" className="mt-6">
            <AlertTriangle className="h-4 w-4" />
            <AlertDescription>{error}</AlertDescription>
          </Alert>
        ) : null}

        {page && !loading ? (
          <div className="mt-6 space-y-6">
            <div>
              <div className="mb-2 flex items-start justify-between gap-2">
                <p className="break-all font-mono text-xs text-muted-foreground">{page.url}</p>
                <Button variant="ghost" size="sm" asChild className="shrink-0">
                  <a href={page.url} target="_blank" rel="noopener noreferrer">
                    <ExternalLink className="h-3.5 w-3.5" />
                  </a>
                </Button>
              </div>
              <div className="flex items-center gap-2">
                <Badge variant="outline">{page.intent}</Badge>
                {typeof page.seoScore === "number" ? (
                  <Badge variant="secondary">SEO: {Math.round(page.seoScore)}</Badge>
                ) : null}
              </div>
            </div>

            <div className="rounded-lg border border-primary/20 bg-primary/5 p-4">
              <p className="mb-1 text-xs text-muted-foreground">GEO Total Score</p>
              <p className={`text-3xl font-bold ${getScoreColor(page.geoTotalScore)}`}>
                {typeof page.geoTotalScore === "number" ? Math.round(page.geoTotalScore) : "-"}
              </p>
            </div>

            <div>
              <h3 className="mb-3 text-sm font-semibold">Score Breakdown</h3>
              <div className="space-y-1">
                <ScoreItem label="Answer-first" value={page.answerFirst} />
                <ScoreItem label="Citation readiness" value={page.citationReadiness} />
                <ScoreItem label="Entity coverage" value={page.entityCoverage} />
                <ScoreItem label="Freshness" value={page.freshness} />
                <ScoreItem label="Structure" value={page.structure} />
              </div>
            </div>

            {page.topics.length > 0 ? (
              <div>
                <h3 className="mb-3 text-sm font-semibold">Topics</h3>
                <div className="flex flex-wrap gap-2">
                  {page.topics.map((topic, index) => (
                    <Badge key={`topic-${topic}-${index}`} variant="secondary" className="text-xs">
                      {topic}
                    </Badge>
                  ))}
                </div>
              </div>
            ) : null}

            {page.entities.length > 0 ? (
              <div>
                <h3 className="mb-3 text-sm font-semibold">
                  Entities {page.entityCount > 0 ? `(${page.entityCount})` : ""}
                </h3>
                <div className="flex flex-wrap gap-2">
                  {page.entities.slice(0, 20).map((entity, index) => (
                    <Badge key={`entity-${entity}-${index}`} variant="outline" className="text-xs">
                      {entity}
                    </Badge>
                  ))}
                  {page.entities.length > 20 ? (
                    <Badge variant="outline" className="text-xs">
                      +{page.entities.length - 20} more
                    </Badge>
                  ) : null}
                </div>
              </div>
            ) : null}

            {page.promptTest ? (
              <div>
                <h3 className="mb-3 text-sm font-semibold">Prompt Test Results</h3>
                <div className="space-y-2 rounded-lg bg-muted/30 p-4">
                  <div className="flex justify-between text-xs">
                    <span className="text-muted-foreground">Prompts tested</span>
                    <span className="font-medium">{page.promptTest.promptsTested ?? "-"}</span>
                  </div>
                  <div className="flex justify-between text-xs">
                    <span className="text-muted-foreground">Presence score</span>
                    <span className={`font-medium ${getScoreColor(page.promptTest.presenceScore)}`}>
                      {typeof page.promptTest.presenceScore === "number"
                        ? Math.round(page.promptTest.presenceScore)
                        : "-"}
                    </span>
                  </div>
                  <div className="flex justify-between text-xs">
                    <span className="text-muted-foreground">Facts reused score</span>
                    <span className={`font-medium ${getScoreColor(page.promptTest.factsReusedScore)}`}>
                      {typeof page.promptTest.factsReusedScore === "number"
                        ? Math.round(page.promptTest.factsReusedScore)
                        : "-"}
                    </span>
                  </div>
                  <div className="flex justify-between text-xs">
                    <span className="text-muted-foreground">Attribution score</span>
                    <span className={`font-medium ${getScoreColor(page.promptTest.attributionScore)}`}>
                      {typeof page.promptTest.attributionScore === "number"
                        ? Math.round(page.promptTest.attributionScore)
                        : "-"}
                    </span>
                  </div>
                  <div className="flex justify-between text-xs">
                    <span className="text-muted-foreground">GEO visibility score</span>
                    <span className={`font-medium ${getScoreColor(page.promptTest.geoVisibilityScore)}`}>
                      {typeof page.promptTest.geoVisibilityScore === "number"
                        ? Math.round(page.promptTest.geoVisibilityScore)
                        : "-"}
                    </span>
                  </div>
                </div>
              </div>
            ) : null}

            <Alert>
              <AlertDescription className="text-xs">
                GEO metrics are proxy indicators, not guaranteed citations.
              </AlertDescription>
            </Alert>

            {page.updatedAt ? (
              <p className="text-center text-xs text-muted-foreground">
                Last updated: {new Date(page.updatedAt).toLocaleString()}
              </p>
            ) : null}
          </div>
        ) : null}
      </SheetContent>
    </Sheet>
  )
}
