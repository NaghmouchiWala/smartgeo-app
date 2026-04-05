import { Badge } from "@/components/ui/badge"
import { Button } from "@/components/ui/button"
import type { GeoOpportunity } from "@/lib/geo-types"
import { formatActionType } from "@/lib/constants"
import { Eye } from "lucide-react"

interface GeoOpportunitiesTableProps {
  opportunities: GeoOpportunity[]
  onViewDetail: (pageId: string) => void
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

export function GeoOpportunitiesTable({ opportunities, onViewDetail }: GeoOpportunitiesTableProps) {
  return (
    <div className="overflow-x-auto">
      <table className="w-full text-sm">
        <thead>
          <tr className="border-b border-border text-left text-xs font-medium uppercase text-muted-foreground">
            <th className="px-3 py-3">URL</th>
            <th className="px-3 py-3 text-center">AI Visibility</th>
            <th className="px-3 py-3 text-center">SEO</th>
            <th className="px-3 py-3">Intent</th>
            <th className="px-3 py-3">Recommended action</th>
            <th className="px-3 py-3 text-center">Actions</th>
            <th className="px-3 py-3 text-center">Details</th>
          </tr>
        </thead>
        <tbody>
          {opportunities.length === 0 ? (
            <tr>
              <td colSpan={7} className="px-3 py-8 text-center text-muted-foreground">
                No visibility opportunities found
              </td>
            </tr>
          ) : (
            opportunities.map((item) => (
              <tr key={item.pageId} className="border-b border-border transition-colors hover:bg-muted/50">
                <td className="max-w-sm px-3 py-3" title={item.url}>
                  <div className="space-y-1">
                    <p className="truncate font-mono text-xs">{item.url}</p>
                    {item.quickWinReason ? (
                      <p className="line-clamp-1 text-[11px] text-muted-foreground">{item.quickWinReason}</p>
                    ) : null}
                  </div>
                </td>
                <td className={`px-3 py-3 text-center font-semibold ${getScoreColor(item.geoTotalScore)}`}>
                  {typeof item.geoTotalScore === "number" ? Math.round(item.geoTotalScore) : "-"}
                </td>
                <td className="px-3 py-3 text-center text-muted-foreground">
                  {typeof item.seoScore === "number" ? Math.round(item.seoScore) : "-"}
                </td>
                <td className="px-3 py-3">
                  <Badge variant="outline" className="text-xs">
                    {item.intent}
                  </Badge>
                </td>
                <td className="max-w-sm px-3 py-3">
                  <div className="space-y-1">
                    <p className="line-clamp-1 text-xs text-foreground/85">{item.recommendedFocus}</p>
                    {item.mainBlocker ? (
                      <p className="text-[11px] text-muted-foreground">
                        Main blocker: <span className="font-medium text-foreground/80">{item.mainBlocker}</span>
                      </p>
                    ) : null}
                    {item.geoActionTypes.length > 0 ? (
                      <p className="line-clamp-1 text-[11px] text-muted-foreground">
                        Linked: {item.geoActionTypes.map((type) => formatActionType(type)).join(", ")}
                      </p>
                    ) : null}
                  </div>
                </td>
                <td className="px-3 py-3 text-center">
                  {item.geoActionsCount > 0 ? (
                    <Badge variant="secondary" className="text-xs">
                      {item.geoActionsCount}
                    </Badge>
                  ) : (
                    <span className="text-xs text-muted-foreground">0</span>
                  )}
                </td>
                <td className="px-3 py-3 text-center">
                  <Button variant="ghost" size="sm" onClick={() => onViewDetail(item.pageId)}>
                    <Eye className="h-4 w-4" />
                  </Button>
                </td>
              </tr>
            ))
          )}
        </tbody>
      </table>
    </div>
  )
}
