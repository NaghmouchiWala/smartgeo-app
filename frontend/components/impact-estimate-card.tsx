"use client"

import { Card, CardContent, CardHeader, CardTitle } from "@/components/ui/card"
import { Badge } from "@/components/ui/badge"
import { TrendingUp, AlertCircle, Eye } from "lucide-react"
import type { ImpactEstimate } from "@/lib/executions-api"

interface ImpactEstimateCardProps {
  estimate: ImpactEstimate | null
  loading?: boolean
}

export function ImpactEstimateCard({ estimate, loading }: ImpactEstimateCardProps) {
  if (loading) {
    return (
      <Card className="bg-muted/50 animate-pulse">
        <CardHeader className="pb-2">
          <CardTitle className="text-sm font-medium text-muted-foreground">Estimated Impact</CardTitle>
        </CardHeader>
        <CardContent>
          <div className="h-12 bg-muted rounded-md w-full"></div>
        </CardContent>
      </Card>
    )
  }

  if (!estimate) return null

  const isPositive = estimate.estimated_traffic_change_pct > 0
  const isNeutral = estimate.estimated_traffic_change_pct === 0
  const confidenceLabel = `${estimate.confidence.slice(0, 1)}${estimate.confidence.slice(1).toLowerCase()}`
  const isLowConfidence = estimate.confidence === "LOW"
  const hasPageBaseline = estimate.breakdown.some((item) => {
    return item.current_impressions > 0 || item.current_position !== null
  })

  if (!hasPageBaseline) {
    return (
      <Card className="border-[var(--info-line)] bg-[var(--info-bg)]">
        <CardHeader className="pb-2 flex flex-row items-center justify-between space-y-0">
          <CardTitle className="text-sm font-medium flex items-center gap-2">
            <Eye className="h-4 w-4 text-info" />
            Impact tracking
          </CardTitle>
          <Badge variant="secondary">Baseline pending</Badge>
        </CardHeader>
        <CardContent>
          <div className="grid grid-cols-2 gap-4 mt-2 md:grid-cols-4">
            <div className="flex flex-col">
              <span className="text-xs text-muted-foreground">Actions</span>
              <span className="text-2xl font-bold font-data tabular">{estimate.total_actions}</span>
            </div>
            <div className="flex flex-col">
              <span className="text-xs text-muted-foreground">Pages affected</span>
              <span className="text-2xl font-bold font-data tabular">{estimate.pages_affected}</span>
            </div>
            <div className="flex flex-col">
              <span className="text-xs text-muted-foreground">Measurement</span>
              <span className="text-sm font-medium text-foreground">After publish</span>
            </div>
            <div className="flex flex-col">
              <span className="text-xs text-muted-foreground">Baseline</span>
              <span className="text-sm font-medium text-foreground">No page Search Console data yet</span>
            </div>
          </div>
          <div className="mt-4 flex items-start gap-2 rounded-md border bg-background/60 p-2 text-xs text-muted-foreground">
            <AlertCircle className="h-4 w-4 shrink-0 text-info" />
            <p>SmartGEO can preview these changes now; impact measurement starts once Search Console has page data.</p>
          </div>
        </CardContent>
      </Card>
    )
  }

  return (
    <Card className="border-primary/20 bg-primary/5">
      <CardHeader className="pb-2 flex flex-row items-center justify-between space-y-0">
        <CardTitle className="text-sm font-medium flex items-center gap-2">
          <TrendingUp className="h-4 w-4 text-primary" />
          Estimated SEO Impact
        </CardTitle>
        <Badge variant={estimate.confidence === "HIGH" ? "default" : "secondary"}>
          {confidenceLabel} Confidence
        </Badge>
      </CardHeader>
      <CardContent>
        <div className="grid grid-cols-2 gap-4 mt-2 md:grid-cols-4">
          <div className="flex flex-col">
            <span className="text-xs text-muted-foreground">Actions</span>
            <span className="text-2xl font-bold font-data tabular">{estimate.total_actions}</span>
          </div>
          <div className="flex flex-col">
            <span className="text-xs text-muted-foreground">Pages Affected</span>
            <span className="text-2xl font-bold font-data tabular">{estimate.pages_affected}</span>
          </div>
          <div className="flex flex-col">
            <span className="text-xs text-muted-foreground">Traffic Change</span>
            <span className={`text-2xl font-bold font-data tabular ${isPositive ? "text-ok" : isNeutral ? "text-muted-foreground" : "text-bad"}`}>
              {isPositive ? "+" : ""}{estimate.estimated_traffic_change_pct.toFixed(1)}%
            </span>
          </div>
          <div className="flex flex-col">
            <span className="text-xs text-muted-foreground">Impressions Delta</span>
            <div className="flex items-center gap-2 text-sm font-medium mt-1 font-data tabular">
              <span className="flex items-center gap-1" title="Estimated impressions change">
                <Eye className="h-3 w-3 text-muted-foreground" />
                {estimate.estimated_impressions_change >= 0 ? "+" : ""}
                {estimate.estimated_impressions_change.toLocaleString()}
              </span>
            </div>
          </div>
        </div>
        {isLowConfidence && (
          <div className="mt-4 flex items-start gap-2 text-xs text-muted-foreground bg-background/50 p-2 rounded-md border">
            <AlertCircle className="h-4 w-4 text-warn shrink-0" />
            <p>Low confidence estimate due to limited historical GSC data for these specific pages.</p>
          </div>
        )}
      </CardContent>
    </Card>
  )
}
