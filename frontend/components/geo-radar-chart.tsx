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

const dimensions: Array<{
  key: keyof Pick<
    GeoScore,
    "answerFirst" | "citationReadiness" | "entityCoverage" | "freshness" | "structure"
  >
  label: string
  icon: typeof MessageSquare
  description: string
}> = [
  {
    key: "answerFirst",
    label: "Answer-first",
    icon: MessageSquare,
    description: "Content structured to give direct answers up front",
  },
  {
    key: "citationReadiness",
    label: "Citation readiness",
    icon: LinkIcon,
    description: "Attributable sources and reference quality",
  },
  {
    key: "entityCoverage",
    label: "Entity coverage",
    icon: Database,
    description: "Named entities and topic richness",
  },
  {
    key: "freshness",
    label: "Freshness",
    icon: Clock,
    description: "Content recency and update frequency",
  },
  {
    key: "structure",
    label: "Structure",
    icon: Grid3x3,
    description: "Semantic HTML and structured data quality",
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

export function GeoRadarChart({ scores }: GeoRadarChartProps) {
  return (
    <TooltipProvider>
      <div className="space-y-5">
        {dimensions.map((dimension) => {
          const raw = scores[dimension.key]
          const value = raw !== undefined ? Math.round(raw) : 0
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
