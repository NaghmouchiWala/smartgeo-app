import { Badge } from "@/components/ui/badge"
import { Button } from "@/components/ui/button"
import type { GeoOpportunity } from "@/lib/geo-types"
import { Eye } from "lucide-react"

interface GeoOpportunitiesTableProps {
  opportunities: GeoOpportunity[]
  onViewDetail: (pageId: string) => void
}

function getImpactVariant(impact: GeoOpportunity["impact"]): "destructive" | "default" | "secondary" {
  if (impact === "high") {
    return "destructive"
  }
  if (impact === "medium") {
    return "default"
  }
  return "secondary"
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
            <th className="px-3 py-3">Business Impact</th>
            <th className="px-3 py-3 text-center">Details</th>
          </tr>
        </thead>
        <tbody>
          {opportunities.length === 0 ? (
            <tr>
              <td colSpan={6} className="px-3 py-8 text-center text-muted-foreground">
                No visibility opportunities found
              </td>
            </tr>
          ) : (
            opportunities.map((item) => (
              <tr key={item.pageId} className="border-b border-border transition-colors hover:bg-muted/50">
                <td className="max-w-xs truncate px-3 py-3 font-mono text-xs" title={item.url}>
                  {item.url}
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
                <td className="px-3 py-3">
                  <Badge variant={getImpactVariant(item.impact)} className="text-xs">
                    {item.impact}
                  </Badge>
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
