import {
  MessageSquare,
  Link as LinkIcon,
  Database,
  Clock,
  Grid3x3,
} from "lucide-react"
import {
  Tooltip,
  TooltipContent,
  TooltipProvider,
  TooltipTrigger,
} from "@/components/ui/tooltip"
import type { GeoScore } from "@/lib/geo-types"

interface GeoRadarChartProps {
  scores: GeoScore
}

type ScoreKey = keyof Pick<
  GeoScore,
  "answerFirst" | "citationReadiness" | "entityCoverage" | "freshness" | "structure"
>

const dimensions: Array<{
  key: ScoreKey
  label: string
  icon: typeof MessageSquare
  description: string
  recommendation: string
}> = [
  {
    key: "answerFirst",
    label: "Direct Answer Quality",
    icon: MessageSquare,
    description: "How clearly the page answers user questions right away",
    recommendation: "Add a short direct answer block near the top of key pages.",
  },
  {
    key: "citationReadiness",
    label: "AI Citation Potential",
    icon: LinkIcon,
    description: "Likelihood the content can be referenced by AI-generated responses",
    recommendation: "Add trusted references, sources, and verifiable facts.",
  },
  {
    key: "entityCoverage",
    label: "Topical Authority",
    icon: Database,
    description: "Coverage depth of important entities and concepts in your topic",
    recommendation: "Expand entity coverage with related concepts and terminology.",
  },
  {
    key: "freshness",
    label: "Content Freshness",
    icon: Clock,
    description: "Signals that content is recent and regularly updated",
    recommendation: "Refresh stale sections and add recent dates or updates.",
  },
  {
    key: "structure",
    label: "Content Clarity",
    icon: Grid3x3,
    description: "Readability and structure quality for users and machines",
    recommendation: "Improve heading hierarchy, lists, and scan-friendly formatting.",
  },
]

function getBarColor(score: number): string {
  if (score >= 70) return "bg-green-500"
  if (score >= 40) return "bg-amber-500"
  return "bg-destructive"
}

function getTextColor(score: number): string {
  if (score >= 70) return "text-green-600"
  if (score >= 40) return "text-amber-600"
  return "text-destructive"
}

function getStatus(score: number | undefined): string {
  if (score === undefined) return "No data"
  if (score >= 70) return "Strong"
  if (score >= 40) return "Needs work"
  return "Critical"
}

function getStatusClass(score: number | undefined): string {
  if (score === undefined) return "bg-muted text-muted-foreground"
  if (score >= 70) return "bg-green-100 text-green-700"
  if (score >= 40) return "bg-amber-100 text-amber-700"
  return "bg-red-100 text-red-700"
}

export function GeoRadarChart({ scores }: GeoRadarChartProps) {
  const sortedDimensions = dimensions
    .map((dimension) => {
      const raw = scores[dimension.key]
      const value = raw !== undefined ? Math.round(raw) : undefined
      return { ...dimension, value }
    })
    .sort((a, b) => (a.value ?? 101) - (b.value ?? 101))

  return (
    <TooltipProvider>
      <div className="space-y-5">
        {sortedDimensions.map((dimension) => {
          const raw = dimension.value
          const value = raw ?? 0
          const Icon = dimension.icon

          return (
            <div key={dimension.key} className="group">
              <div className="mb-1.5 flex items-center justify-between">
                <Tooltip>
                  <TooltipTrigger asChild>
                    <div className="flex cursor-help items-center gap-2">
                      <Icon className="h-4 w-4 text-muted-foreground transition-colors group-hover:text-primary" />
                      <span className="text-sm font-medium text-foreground">{dimension.label}</span>
                    </div>
                  </TooltipTrigger>
                  <TooltipContent side="top" className="max-w-xs">
                    <p className="text-xs">{dimension.description}</p>
                  </TooltipContent>
                </Tooltip>

                <span
                  className={`tabular-nums text-sm font-bold ${raw !== undefined ? getTextColor(value) : "text-muted-foreground"}`}
                >
                  {raw !== undefined ? value : "--"}
                  <span className="ml-0.5 text-xs font-normal text-muted-foreground">/100</span>
                </span>
              </div>

              <div className="relative h-2.5 w-full overflow-hidden rounded-full bg-muted">
                <div
                  className={`absolute inset-y-0 left-0 rounded-full transition-all duration-700 ease-out ${raw !== undefined ? getBarColor(value) : "bg-muted-foreground/20"}`}
                  style={{ width: `${raw !== undefined ? value : 0}%` }}
                />
                <div className="absolute inset-y-0 left-[40%] w-px bg-border/60" />
                <div className="absolute inset-y-0 left-[70%] w-px bg-border/60" />
              </div>
              <div className="mt-1.5 flex items-center justify-between gap-2">
                <span className="text-xs text-muted-foreground">{dimension.recommendation}</span>
                <span
                  className={`shrink-0 rounded-full px-2 py-0.5 text-[10px] font-semibold ${getStatusClass(raw)}`}
                >
                  {getStatus(raw)}
                </span>
              </div>
            </div>
          )
        })}

        <div className="flex items-center gap-4 border-t border-border pt-2">
          <div className="flex items-center gap-1.5">
            <div className="h-2 w-2 rounded-full bg-destructive" />
            <span className="text-xs text-muted-foreground">&lt; 40</span>
          </div>
          <div className="flex items-center gap-1.5">
            <div className="h-2 w-2 rounded-full bg-amber-500" />
            <span className="text-xs text-muted-foreground">40 - 69</span>
          </div>
          <div className="flex items-center gap-1.5">
            <div className="h-2 w-2 rounded-full bg-green-500" />
            <span className="text-xs text-muted-foreground">70+</span>
          </div>
        </div>
      </div>
    </TooltipProvider>
  )
}
