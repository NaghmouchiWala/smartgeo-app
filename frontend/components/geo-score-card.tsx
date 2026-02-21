import { Card, CardContent, CardHeader, CardTitle } from "@/components/ui/card"
import {
  Tooltip,
  TooltipContent,
  TooltipProvider,
  TooltipTrigger,
} from "@/components/ui/tooltip"
import type { LucideIcon } from "lucide-react"
import { Info } from "lucide-react"

interface GeoScoreCardProps {
  title: string
  score: number | undefined
  icon: LucideIcon
  tooltip?: string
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

export function GeoScoreCard({ title, score, icon: Icon, tooltip }: GeoScoreCardProps) {
  return (
    <Card>
      <CardHeader className="flex flex-row items-center justify-between space-y-0 pb-2">
        <div className="flex items-center gap-1.5">
          <CardTitle className="text-sm font-medium">{title}</CardTitle>
          {tooltip ? (
            <TooltipProvider>
              <Tooltip>
                <TooltipTrigger asChild>
                  <Info className="h-3.5 w-3.5 cursor-help text-muted-foreground" />
                </TooltipTrigger>
                <TooltipContent className="max-w-xs">
                  <p className="text-xs">{tooltip}</p>
                </TooltipContent>
              </Tooltip>
            </TooltipProvider>
          ) : null}
        </div>
        <Icon className="h-4 w-4 text-primary" />
      </CardHeader>
      <CardContent>
        <p className={`text-2xl font-bold font-data ${getScoreColor(score)}`}>
          {typeof score === "number" ? Math.round(score) : "-"}
        </p>
      </CardContent>
    </Card>
  )
}
