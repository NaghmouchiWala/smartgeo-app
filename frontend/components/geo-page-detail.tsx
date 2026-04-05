"use client"

import { useEffect, useMemo, useState, type ElementType } from "react"
import { getGeoPageDetail } from "@/lib/geo-api"
import type { GeoActionSummary, GeoPageDetail } from "@/lib/geo-types"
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
import { Card, CardContent, CardHeader, CardTitle } from "@/components/ui/card"
import { StatusBadge } from "@/components/ui/status-badge"
import { formatActionType } from "@/lib/constants"
import {
  Activity,
  AlertTriangle,
  Award,
  Clock,
  ExternalLink,
  Layers3,
  LayoutList,
  Lightbulb,
  Link as LinkIcon,
  MessageSquare,
  Quote,
  Search,
  Sparkles,
  Target,
  WandSparkles,
} from "lucide-react"
import { cn } from "@/lib/utils"

interface GeoPageDetailDrawerProps {
  projectId: string
  pageId: string | null
  isOpen: boolean
  onClose: () => void
}

type DriverDescriptor = {
  key: "answer" | "citation" | "authority" | "freshness" | "clarity"
  label: string
  value: number | undefined
  recommendation: string
  icon: ElementType
}

const SCORE_KEY_LABELS: Record<string, string> = {
  answer_first_score: "Direct answer quality",
  citation_readiness_score: "AI citation potential",
  entity_coverage_score: "Topical authority",
  freshness_score: "Content freshness",
  structure_score: "Content clarity",
}

function getScoreColor(score: number | undefined): string {
  if (score === undefined) {
    return "text-muted-foreground"
  }
  if (score >= 70) {
    return "text-green-600 dark:text-green-500"
  }
  if (score >= 40) {
    return "text-amber-600 dark:text-amber-500"
  }
  return "text-destructive dark:text-red-500"
}

function getStatus(value: number | undefined): string {
  if (value === undefined) return "No data"
  if (value >= 70) return "Strong"
  if (value >= 40) return "Needs work"
  return "Critical"
}

function getStatusClass(value: number | undefined): string {
  if (value === undefined) return "bg-muted text-muted-foreground"
  if (value >= 70) return "bg-green-500/15 text-green-700 dark:bg-green-500/10 dark:text-green-400"
  if (value >= 40) return "bg-amber-500/15 text-amber-700 dark:bg-amber-500/10 dark:text-amber-400"
  return "bg-destructive/15 text-destructive dark:bg-destructive/10 dark:text-red-400"
}

function clampText(value: string, max = 140): string {
  const trimmed = value.trim()
  if (trimmed.length <= max) {
    return trimmed
  }
  return `${trimmed.slice(0, max - 1).trimEnd()}…`
}

function summarizeValue(value: unknown): string | null {
  if (typeof value === "string") {
    return clampText(value)
  }
  if (typeof value === "number") {
    return String(value)
  }
  if (typeof value === "boolean") {
    return value ? "Yes" : "No"
  }
  if (Array.isArray(value)) {
    return value.length === 0 ? null : `${value.length} item${value.length === 1 ? "" : "s"}`
  }
  if (!value || typeof value !== "object") {
    return null
  }

  const candidate = value as Record<string, unknown>
  const preferredKeys = ["title", "summary", "text", "content", "excerpt", "meta_description", "html"]
  for (const key of preferredKeys) {
    const field = candidate[key]
    if (typeof field === "string" && field.trim()) {
      return clampText(field)
    }
  }
  for (const [key, field] of Object.entries(candidate)) {
    if (typeof field === "string" && field.trim()) {
      return clampText(`${key}: ${field}`)
    }
  }
  const keys = Object.keys(candidate)
  return keys.length > 0 ? `${keys.length} structured field${keys.length === 1 ? "" : "s"}` : null
}

function describeActionEvidence(action: GeoActionSummary): string | null {
  const current = summarizeValue(action.current)
  if (current) {
    return `Current state: ${current}`
  }
  if (action.scoreKey && typeof action.scoreValue === "number") {
    return `${SCORE_KEY_LABELS[action.scoreKey] ?? "Target metric"} is currently ${Math.round(action.scoreValue)}/100.`
  }
  return null
}

function describeActionOutcome(action: GeoActionSummary): string | null {
  const proposed = summarizeValue(action.proposed)
  if (proposed) {
    return `Suggested update: ${proposed}`
  }
  return null
}

function CircularScore({ score }: { score: number | undefined }) {
  const targetValue = score ?? 0
  const [animatedValue, setAnimatedValue] = useState(0)
  const radius = 38
  const circumference = 2 * Math.PI * radius
  const strokeDashoffset = circumference - (animatedValue / 100) * circumference
  const colorClass = getScoreColor(score)

  useEffect(() => {
    if (score === undefined) {
      setAnimatedValue(0)
      return
    }

    const animationFrame = requestAnimationFrame(() => {
      setAnimatedValue(targetValue)
    })

    return () => cancelAnimationFrame(animationFrame)
  }, [score, targetValue])

  const strokeColor =
    score === undefined ? "currentColor" : score >= 70 ? "#16a34a" : score >= 40 ? "#d97706" : "#dc2626"

  return (
    <div className="relative flex items-center justify-center p-2">
      <svg className="h-28 w-28 -rotate-90 transform drop-shadow-sm">
        <circle
          className="text-muted/30"
          strokeWidth="6"
          stroke="currentColor"
          fill="transparent"
          r={radius}
          cx="56"
          cy="56"
        />
        <circle
          className="transition-all duration-1000 ease-out"
          strokeWidth="6"
          strokeDasharray={circumference}
          strokeDashoffset={strokeDashoffset}
          strokeLinecap="round"
          stroke={score === undefined ? "currentColor" : strokeColor}
          fill="transparent"
          r={radius}
          cx="56"
          cy="56"
          style={{ opacity: score === undefined ? 0.2 : 1 }}
        />
      </svg>
      <div className="absolute inset-0 flex flex-col items-center justify-center">
        <span className={`text-4xl font-black tracking-tighter ${colorClass}`}>
          {score !== undefined ? Math.round(animatedValue) : "-"}
        </span>
        <span className="text-[10px] font-bold uppercase tracking-widest text-muted-foreground/70">
          / 100
        </span>
      </div>
    </div>
  )
}

function ScoreItem({
  label,
  value,
  recommendation,
  icon: Icon,
}: {
  label: string
  value: number | undefined
  recommendation: string
  icon: ElementType
}) {
  const statusBg =
    value === undefined ? "bg-muted" : value >= 70 ? "bg-green-500" : value >= 40 ? "bg-amber-500" : "bg-destructive"

  return (
    <div className="group relative overflow-hidden rounded-xl border border-border/60 bg-card p-3 shadow-sm transition-all hover:border-primary/20 hover:bg-muted/20">
      <div className="mb-3 flex items-center justify-between gap-3">
        <div className="flex items-center gap-2.5">
          <div className="rounded-lg bg-primary/10 p-1.5 text-primary">
            <Icon className="h-4 w-4" />
          </div>
          <span className="text-sm font-semibold">{label}</span>
        </div>
        <div className="flex items-center gap-2">
          <span
            className={cn(
              "rounded-full px-2 py-0.5 text-[10px] font-bold uppercase tracking-wide",
              getStatusClass(value),
            )}
          >
            {getStatus(value)}
          </span>
          <span className={cn("w-8 text-right text-sm font-bold", getScoreColor(value))}>
            {typeof value === "number" ? Math.round(value) : "-"}
          </span>
        </div>
      </div>
      <div className="mb-2 h-1.5 w-full overflow-hidden rounded-full bg-muted/60">
        <div className={cn("h-full transition-all duration-1000", statusBg)} style={{ width: `${value || 0}%` }} />
      </div>
      <p className="text-xs leading-relaxed text-muted-foreground">{recommendation}</p>
    </div>
  )
}

function ActionCard({ action }: { action: GeoActionSummary }) {
  const evidence = describeActionEvidence(action)
  const outcome = describeActionOutcome(action)
  const scoreLabel = action.scoreKey ? SCORE_KEY_LABELS[action.scoreKey] ?? "Related driver" : null

  return (
    <Card className="gap-4 border-border/60 bg-card/80 py-4">
      <CardHeader className="px-4 pb-0">
        <div className="flex items-start justify-between gap-3">
          <div className="space-y-1">
            <CardTitle className="text-sm">{formatActionType(action.type)}</CardTitle>
            {scoreLabel ? (
              <p className="text-xs text-muted-foreground">
                Targets {scoreLabel}
                {typeof action.scoreValue === "number" ? ` (${Math.round(action.scoreValue)}/100)` : ""}
              </p>
            ) : null}
          </div>
          <StatusBadge status={action.status} />
        </div>
      </CardHeader>
      <CardContent className="space-y-2 px-4 text-xs text-muted-foreground">
        <p className="leading-relaxed text-foreground/85">{action.rationale || "SmartGEO detected this as a relevant next move for this page."}</p>
        {evidence ? <p>{evidence}</p> : null}
        {outcome ? <p>{outcome}</p> : null}
      </CardContent>
    </Card>
  )
}

export function GeoPageDetailDrawer({ projectId, pageId, isOpen, onClose }: GeoPageDetailDrawerProps) {
  const [page, setPage] = useState<GeoPageDetail | null>(null)
  const [loading, setLoading] = useState(false)
  const [error, setError] = useState<string | null>(null)

  const drivers = useMemo<DriverDescriptor[]>(
    () => {
      if (!page) {
        return []
      }

      const items: DriverDescriptor[] = [
        {
          key: "answer",
          label: "Direct answer quality",
          value: page.answerFirst,
          recommendation: "Add a concise answer block near the top so AI systems can extract the page value fast.",
          icon: MessageSquare,
        },
        {
          key: "citation",
          label: "AI citation potential",
          value: page.citationReadiness,
          recommendation: "Support claims with trusted references and factual, source-backed language.",
          icon: Quote,
        },
        {
          key: "authority",
          label: "Topical authority",
          value: page.entityCoverage,
          recommendation: "Cover the core entities and related concepts this page should clearly own.",
          icon: Award,
        },
        {
          key: "freshness",
          label: "Content freshness",
          value: page.freshness,
          recommendation: "Refresh outdated sections and reinforce recency with visible update signals.",
          icon: Clock,
        },
        {
          key: "clarity",
          label: "Content clarity",
          value: page.structure,
          recommendation: "Improve headings, lists, and formatting so the page is easier to parse and quote.",
          icon: LayoutList,
        },
      ]

      return items.sort((a, b) => (a.value ?? 101) - (b.value ?? 101))
    },
    [page],
  )

  const nextSteps = useMemo(() => {
    if (!page) {
      return []
    }

    const fromActions = page.geoActions.slice(0, 3).map((action) => ({
      title: formatActionType(action.type),
      description: action.rationale || page.recommendedFocus || "Use this action to close the weakest AI visibility gap on the page.",
    }))
    if (fromActions.length > 0) {
      return fromActions
    }

    return drivers.slice(0, 3).map((driver) => ({
      title: driver.label,
      description: driver.recommendation,
    }))
  }, [drivers, page])

  const pageWhyItMatters = useMemo(() => {
    if (!page) {
      return ""
    }
    if (page.quickWinReason) {
      return page.quickWinReason
    }

    const mainBlocker = page.mainBlocker ? page.mainBlocker.toLowerCase() : "core AI visibility signals"
    if (typeof page.seoScore === "number" && page.seoScore < 60) {
      return (
        `This page is not yet a clear quick win because both SEO (${page.seoScore}/100) and AI visibility ` +
        `(${page.geoTotalScore ?? 0}/100) need work. Start by fixing ${mainBlocker} before expecting faster AI gains.`
      )
    }

    return (
      `This page already shows some search value, but its AI visibility is being held back by ${mainBlocker}. ` +
      `Fixing the weakest drivers below is the fastest way to improve it.`
    )
  }, [page])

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
        setError(response.error || "Failed to load page visibility details")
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
      <SheetContent className="w-full overflow-y-auto border-l shadow-2xl sm:max-w-lg">
        <SheetHeader className="mb-6 border-b border-border/50 pb-6">
          <SheetTitle className="flex items-center gap-2 text-xl font-bold">
            <Sparkles className="h-5 w-5 text-primary" />
            AI Visibility Detail
          </SheetTitle>
          <SheetDescription>Understand why this page is underperforming in AI search and what to fix next.</SheetDescription>
        </SheetHeader>

        {loading ? (
          <div className="space-y-6">
            <Skeleton className="h-24 w-full" />
            <Skeleton className="h-32 w-full" />
            <Skeleton className="h-48 w-full" />
            <Skeleton className="h-24 w-full" />
          </div>
        ) : null}

        {error ? (
          <Alert variant="destructive" className="mb-6">
            <AlertTriangle className="h-4 w-4" />
            <AlertDescription>{error}</AlertDescription>
          </Alert>
        ) : null}

        {page && !loading ? (
          <div className="animate-in fade-in slide-in-from-right-4 space-y-8 pb-8 duration-500">
            <div className="space-y-3">
              <div className="flex items-center gap-2">
                <Badge variant="outline" className="bg-background text-[10px] font-bold uppercase tracking-wider text-foreground/80">
                  {page.intent}
                </Badge>
                {typeof page.seoScore === "number" ? (
                  <Badge variant="secondary" className="bg-muted text-[10px] font-medium uppercase text-muted-foreground">
                    SEO: {Math.round(page.seoScore)}
                  </Badge>
                ) : null}
                {page.geoActionsCount > 0 ? (
                  <Badge variant="secondary" className="bg-primary/10 text-[10px] font-medium uppercase text-primary">
                    {page.geoActionsCount} SmartGEO action{page.geoActionsCount === 1 ? "" : "s"}
                  </Badge>
                ) : null}
              </div>
              <div className="flex items-center gap-2 rounded-lg bg-muted/40 p-3 ring-1 ring-border/50">
                <LinkIcon className="h-4 w-4 shrink-0 text-muted-foreground" />
                <p className="truncate font-mono text-[11px] text-muted-foreground" title={page.url}>
                  {page.url}
                </p>
                <Button variant="ghost" size="icon" asChild className="ml-auto h-6 w-6 shrink-0 shadow-sm hover:bg-background">
                  <a href={page.url} target="_blank" rel="noopener noreferrer">
                    <ExternalLink className="h-3 w-3" />
                  </a>
                </Button>
              </div>
            </div>

            <div className="relative overflow-hidden rounded-2xl border border-primary/20 bg-gradient-to-br from-primary/10 via-primary/5 to-background p-6 shadow-sm">
              <div className="relative z-10 flex flex-col items-center justify-center gap-2">
                <h3 className="text-sm font-semibold text-foreground/80">Overall AI Visibility</h3>
                <CircularScore score={page.geoTotalScore} />
                <p className="max-w-[250px] text-center text-xs text-muted-foreground">
                  Scored out of 100 based on core AI search drivers.
                </p>
              </div>
              <div className="absolute -left-12 -top-12 h-32 w-32 rounded-full bg-primary/5 blur-2xl" />
              <div className="absolute -bottom-8 -right-8 h-24 w-24 rounded-full bg-primary/10 blur-xl" />
            </div>

            <Card className="gap-4 border-primary/10 bg-primary/5 py-5">
              <CardHeader className="px-5 pb-0">
                <CardTitle className="flex items-center gap-2 text-sm">
                  <Target className="h-4 w-4 text-primary" />
                  Why this page matters
                </CardTitle>
              </CardHeader>
              <CardContent className="space-y-4 px-5">
                <p className="text-sm leading-relaxed text-foreground/85">
                  {pageWhyItMatters}
                </p>
                <div className="grid grid-cols-2 gap-3 md:grid-cols-4">
                  <div className="rounded-xl border border-border/60 bg-background/80 p-3">
                    <p className="text-[11px] uppercase tracking-wide text-muted-foreground">AI Visibility</p>
                    <p className={cn("mt-1 text-lg font-bold", getScoreColor(page.geoTotalScore))}>{page.geoTotalScore ?? "-"}</p>
                  </div>
                  <div className="rounded-xl border border-border/60 bg-background/80 p-3">
                    <p className="text-[11px] uppercase tracking-wide text-muted-foreground">SEO</p>
                    <p className="mt-1 text-lg font-bold text-foreground">{page.seoScore ?? "-"}</p>
                  </div>
                  <div className="rounded-xl border border-border/60 bg-background/80 p-3">
                    <p className="text-[11px] uppercase tracking-wide text-muted-foreground">Main blocker</p>
                    <p className="mt-1 text-sm font-semibold text-foreground">{page.mainBlocker || "Not available"}</p>
                  </div>
                  <div className="rounded-xl border border-border/60 bg-background/80 p-3">
                    <p className="text-[11px] uppercase tracking-wide text-muted-foreground">Search demand</p>
                    <p className="mt-1 text-sm font-semibold text-foreground">
                      {typeof page.impressions === "number" ? `${page.impressions.toLocaleString()} impressions` : "Not available"}
                    </p>
                  </div>
                </div>
                {page.topBlockers.length > 0 ? (
                  <div className="flex flex-wrap gap-2">
                    {page.topBlockers.map((blocker) => (
                      <Badge key={blocker} variant="secondary" className="text-xs">
                        {blocker}
                      </Badge>
                    ))}
                  </div>
                ) : null}
              </CardContent>
            </Card>

            <Card className="gap-4 py-5">
              <CardHeader className="px-5 pb-0">
                <CardTitle className="flex items-center gap-2 text-sm">
                  <Lightbulb className="h-4 w-4 text-primary" />
                  What to do next
                </CardTitle>
              </CardHeader>
              <CardContent className="space-y-3 px-5">
                {page.recommendedFocus ? (
                  <div className="rounded-xl border border-amber-500/20 bg-amber-500/5 p-3 text-sm text-foreground/85">
                    {page.recommendedFocus}
                  </div>
                ) : null}
                <div className="space-y-3">
                  {nextSteps.map((step, index) => (
                    <div key={`${step.title}-${index}`} className="flex gap-3 rounded-xl border border-border/60 bg-card/70 p-3">
                      <div className="flex h-6 w-6 shrink-0 items-center justify-center rounded-full bg-primary/10 text-xs font-bold text-primary">
                        {index + 1}
                      </div>
                      <div className="space-y-1">
                        <p className="text-sm font-semibold text-foreground">{step.title}</p>
                        <p className="text-xs leading-relaxed text-muted-foreground">{step.description}</p>
                      </div>
                    </div>
                  ))}
                </div>
              </CardContent>
            </Card>

            <div>
              <h3 className="mb-4 flex items-center text-sm font-bold text-foreground/90">
                <Activity className="mr-2 h-4 w-4 text-primary" /> Key visibility drivers
              </h3>
              <div className="space-y-3">
                {drivers.map((driver) => (
                  <ScoreItem
                    key={driver.key}
                    label={driver.label}
                    value={driver.value}
                    recommendation={driver.recommendation}
                    icon={driver.icon}
                  />
                ))}
              </div>
            </div>

            <div className="space-y-4">
              <div className="flex items-center justify-between gap-3">
                <h3 className="flex items-center text-sm font-bold text-foreground/90">
                  <WandSparkles className="mr-2 h-4 w-4 text-primary" />
                  Suggested SmartGEO actions
                </h3>
                {page.geoActionsCount > 0 ? (
                  <Badge variant="outline" className="text-[10px] uppercase tracking-wide">
                    {page.geoActionsCount} linked
                  </Badge>
                ) : null}
              </div>
              {page.geoActions.length === 0 ? (
                <Alert>
                  <AlertDescription className="text-xs leading-relaxed">
                    No page-level SmartGEO actions are linked yet. The weakest drivers above still show what should be fixed first.
                  </AlertDescription>
                </Alert>
              ) : (
                <div className="space-y-3">
                  {page.geoActions.map((action) => (
                    <ActionCard key={action.id} action={action} />
                  ))}
                </div>
              )}
            </div>

            {(page.topics.length > 0 || page.entities.length > 0) && (
              <div className="grid gap-6 rounded-xl border border-border/50 bg-muted/20 p-5">
                {page.topics.length > 0 && (
                  <div>
                    <h3 className="mb-3 flex items-center text-[13px] font-semibold text-foreground/80">
                      <Search className="mr-2 h-3.5 w-3.5 text-primary/70" />
                      Recognized topics
                    </h3>
                    <div className="flex flex-wrap gap-1.5">
                      {page.topics.map((topic, index) => (
                        <Badge
                          key={`topic-${topic}-${index}`}
                          variant="secondary"
                          className="border border-primary/10 bg-primary/10 font-medium text-primary shadow-none backdrop-blur-sm hover:bg-primary/15"
                        >
                          {topic}
                        </Badge>
                      ))}
                    </div>
                  </div>
                )}

                {page.entities.length > 0 && (
                  <div>
                    <h3 className="mb-3 flex items-center text-[13px] font-semibold text-foreground/80">
                      <Layers3 className="mr-2 h-3.5 w-3.5 text-primary/70" />
                      Top entities {page.entityCount > 0 ? `(${page.entityCount})` : ""}
                    </h3>
                    <div className="flex flex-wrap gap-1.5">
                      {page.entities.slice(0, 15).map((entity, index) => (
                        <Badge
                          key={`entity-${entity}-${index}`}
                          variant="outline"
                          className="border border-primary/10 bg-primary/5 text-foreground/80 shadow-none backdrop-blur-sm"
                        >
                          {entity}
                        </Badge>
                      ))}
                      {page.entities.length > 15 ? (
                        <Badge
                          variant="outline"
                          className="border border-primary/10 bg-primary/5 font-normal text-muted-foreground shadow-none backdrop-blur-sm"
                        >
                          +{page.entities.length - 15} more
                        </Badge>
                      ) : null}
                    </div>
                  </div>
                )}
              </div>
            )}

            {page.promptTest ? (
              <Card className="gap-4 py-5">
                <CardHeader className="px-5 pb-0">
                  <CardTitle className="text-sm">AI response checks</CardTitle>
                </CardHeader>
                <CardContent className="grid grid-cols-2 gap-3 px-5 md:grid-cols-4">
                  <div className="rounded-xl border border-border/60 bg-card/80 p-3">
                    <p className="text-[11px] uppercase tracking-wide text-muted-foreground">Tests run</p>
                    <p className="mt-1 text-sm font-semibold text-foreground">{page.promptTest.promptsTested ?? "-"}</p>
                  </div>
                  <div className="rounded-xl border border-border/60 bg-card/80 p-3">
                    <p className="text-[11px] uppercase tracking-wide text-muted-foreground">Content match</p>
                    <p className={cn("mt-1 text-sm font-semibold", getScoreColor(page.promptTest.presenceScore))}>
                      {page.promptTest.presenceScore ?? "-"}
                    </p>
                  </div>
                  <div className="rounded-xl border border-border/60 bg-card/80 p-3">
                    <p className="text-[11px] uppercase tracking-wide text-muted-foreground">Fact reuse</p>
                    <p className={cn("mt-1 text-sm font-semibold", getScoreColor(page.promptTest.factsReusedScore))}>
                      {page.promptTest.factsReusedScore ?? "-"}
                    </p>
                  </div>
                  <div className="rounded-xl border border-border/60 bg-card/80 p-3">
                    <p className="text-[11px] uppercase tracking-wide text-muted-foreground">Source mention</p>
                    <p className={cn("mt-1 text-sm font-semibold", getScoreColor(page.promptTest.attributionScore))}>
                      {page.promptTest.attributionScore ?? "-"}
                    </p>
                  </div>
                </CardContent>
              </Card>
            ) : null}

            <div className="space-y-3 border-t border-border/50 pt-4">
              <Alert className="border-muted bg-muted/40 text-muted-foreground">
                <AlertDescription className="text-[11px] leading-relaxed">
                  AI visibility metrics are proxy indicators based on observable signals. They help prioritize content work, but they do not guarantee citations.
                </AlertDescription>
              </Alert>

              {page.updatedAt ? (
                <p className="text-center text-[11px] font-medium text-muted-foreground/60">
                  Last updated: {new Date(page.updatedAt).toLocaleString()}. Review again after the next crawl.
                </p>
              ) : null}
            </div>
          </div>
        ) : null}
      </SheetContent>
    </Sheet>
  )
}
