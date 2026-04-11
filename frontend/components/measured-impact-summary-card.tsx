"use client"

import { Badge } from "@/components/ui/badge"
import { Card, CardContent, CardDescription, CardHeader, CardTitle } from "@/components/ui/card"
import { Skeleton } from "@/components/ui/skeleton"
import { formatActionType } from "@/lib/constants"
import { ArrowUpRight, BarChart3, MousePointerClick, TrendingUp } from "lucide-react"

export interface MeasuredImpactSummaryMetrics {
  clicks_delta_abs: number
  clicks_delta_pct: number | null
  impressions_delta_abs: number
  impressions_delta_pct: number | null
  ctr_delta_points: number | null
  position_improvement: number | null
}

export interface MeasuredImpactTopGain {
  page_id: string
  url: string
  clicks_delta_abs: number
  clicks_delta_pct: number | null
  impressions_delta_abs: number
  published_at?: string | null
  action_types: string[]
}

export interface MeasuredImpactState {
  enabled: boolean
  connected: boolean
  syncing: boolean
  status: "not_connected" | "not_ready" | "collecting" | "ready"
  window_days: number
  data_through_date?: string | null
  computed_at?: string | null
  message?: string | null
  small_sample: boolean
  summary?: MeasuredImpactSummaryMetrics | null
  top_gains: MeasuredImpactTopGain[]
  measured_pages_count: number
  pending_measurement_count: number
}

type Props = {
  loading: boolean
  impact: MeasuredImpactState | null
}

function formatDate(value?: string | null): string {
  if (!value) return "--"
  const parsed = new Date(value)
  if (Number.isNaN(parsed.getTime())) return value
  return parsed.toLocaleDateString(undefined, { month: "short", day: "numeric", year: "numeric" })
}

function formatSignedInt(value: number): string {
  if (value === 0) return "0"
  return value > 0 ? `+${value.toLocaleString()}` : value.toLocaleString()
}

function formatSignedFloat(value: number | null | undefined, suffix = "%", digits = 1): string {
  if (value === null || value === undefined) return "--"
  const rounded = Number(value.toFixed(digits))
  if (rounded === 0) return `0${suffix}`
  return rounded > 0 ? `+${rounded}${suffix}` : `${rounded}${suffix}`
}

function toneClass(value: number | null | undefined): string {
  if (value === null || value === undefined || value === 0) return "text-foreground"
  return value > 0 ? "text-green-700" : "text-rose-700"
}

export function MeasuredImpactSummaryCard({ loading, impact }: Props) {
  const current = impact
  const headerMeta = current?.data_through_date
    ? `Pages updated via SmartGEO ? ${current.window_days}-day comparison ? Data through ${formatDate(current.data_through_date)}`
    : `Pages updated via SmartGEO ? ${current?.window_days ?? 14}-day comparison`

  if (!loading && !current) {
    return null
  }

  return (
    <Card className="border-green-200/70 bg-gradient-to-br from-background via-green-50/50 to-background">
      <CardHeader className="pb-3">
        <div className="flex flex-col gap-3 sm:flex-row sm:items-start sm:justify-between">
          <div>
            <div className="flex items-center gap-2">
              <CardTitle className="text-base">Measured Impact</CardTitle>
              {current?.small_sample ? <Badge variant="outline">Small sample</Badge> : null}
              {current?.syncing ? <Badge variant="secondary">Syncing GSC</Badge> : null}
            </div>
            <CardDescription>{headerMeta}</CardDescription>
          </div>
          {current?.status === "ready" ? (
            <div className="rounded-lg border border-border/60 bg-background/70 px-3 py-2 text-right text-sm">
              <p className="font-medium text-foreground">{current.measured_pages_count} measured pages</p>
              <p className="text-muted-foreground">{current.pending_measurement_count} still collecting</p>
            </div>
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
        ) : current?.status !== "ready" ? (
          <div className="rounded-xl border border-dashed border-border bg-background/70 p-5">
            <p className="text-sm font-medium text-foreground">
              {current?.status === "not_connected"
                ? "Connect Google Search Console to measure real impact"
                : current?.status === "collecting"
                  ? "Measured impact is still collecting data"
                  : "Measured impact is not ready yet"}
            </p>
            <p className="mt-1 text-sm text-muted-foreground">
              {current?.message || "Measured impact will appear once published changes collect enough Google Search Console data."}
            </p>
          </div>
        ) : (
          <>
            <div className="grid gap-4 md:grid-cols-4">
              <div className="rounded-xl border border-border/60 bg-background/70 p-4">
                <div className="flex items-center justify-between">
                  <p className="text-xs uppercase tracking-wide text-muted-foreground">Clicks</p>
                  <MousePointerClick className="h-4 w-4 text-green-700" />
                </div>
                <p className={`mt-3 text-3xl font-bold font-data ${toneClass(current.summary?.clicks_delta_abs)}`}>{formatSignedInt(current.summary?.clicks_delta_abs ?? 0)}</p>
                <p className="text-xs text-muted-foreground">vs pre-publish baseline ({formatSignedFloat(current.summary?.clicks_delta_pct)})</p>
              </div>
              <div className="rounded-xl border border-border/60 bg-background/70 p-4">
                <div className="flex items-center justify-between">
                  <p className="text-xs uppercase tracking-wide text-muted-foreground">Impressions</p>
                  <BarChart3 className="h-4 w-4 text-green-700" />
                </div>
                <p className={`mt-3 text-3xl font-bold font-data ${toneClass(current.summary?.impressions_delta_abs)}`}>{formatSignedInt(current.summary?.impressions_delta_abs ?? 0)}</p>
                <p className="text-xs text-muted-foreground">Observed search exposure ({formatSignedFloat(current.summary?.impressions_delta_pct)})</p>
              </div>
              <div className="rounded-xl border border-border/60 bg-background/70 p-4">
                <div className="flex items-center justify-between">
                  <p className="text-xs uppercase tracking-wide text-muted-foreground">CTR</p>
                  <TrendingUp className="h-4 w-4 text-green-700" />
                </div>
                <p className={`mt-3 text-3xl font-bold font-data ${toneClass(current.summary?.ctr_delta_points)}`}>{formatSignedFloat(current.summary?.ctr_delta_points, " pts", 2)}</p>
                <p className="text-xs text-muted-foreground">Change in click-through rate</p>
              </div>
              <div className="rounded-xl border border-border/60 bg-background/70 p-4">
                <div className="flex items-center justify-between">
                  <p className="text-xs uppercase tracking-wide text-muted-foreground">Avg position</p>
                  <ArrowUpRight className="h-4 w-4 text-green-700" />
                </div>
                <p className={`mt-3 text-3xl font-bold font-data ${toneClass(current.summary?.position_improvement)}`}>{current.summary?.position_improvement != null ? `? ${current.summary.position_improvement}` : "--"}</p>
                <p className="text-xs text-muted-foreground">Average ranking position improved</p>
              </div>
            </div>

            <div className="grid gap-4 lg:grid-cols-[minmax(0,1.5fr)_minmax(280px,0.8fr)]">
              <div className="rounded-xl border border-border/60 bg-background/70 p-4">
                <div className="mb-3 flex items-center justify-between">
                  <div>
                    <p className="text-sm font-medium text-foreground">Top gains</p>
                    <p className="text-sm text-muted-foreground">Pages with the strongest measured click lift after publishing</p>
                  </div>
                </div>
                {current.top_gains.length === 0 ? (
                  <p className="text-sm text-muted-foreground">No positive page-level gains have been measured yet.</p>
                ) : (
                  <div className="space-y-3">
                    {current.top_gains.map((gain) => (
                      <div key={`${gain.page_id}-${gain.url}`} className="rounded-lg border border-border/60 bg-background px-4 py-3">
                        <div className="flex flex-col gap-2 sm:flex-row sm:items-start sm:justify-between">
                          <div className="min-w-0">
                            <p className="truncate text-sm font-medium text-foreground">{gain.url.replace(/^https?:\/\//, "")}</p>
                            <div className="mt-1 flex flex-wrap items-center gap-2 text-xs text-muted-foreground">
                              {gain.action_types.map((type) => (
                                <Badge key={type} variant="outline" className="text-[11px]">{formatActionType(type)}</Badge>
                              ))}
                              {gain.published_at ? <span>Published {formatDate(gain.published_at)}</span> : null}
                            </div>
                          </div>
                          <div className="text-right text-sm">
                            <p className="font-medium text-green-700">{formatSignedInt(gain.clicks_delta_abs)} clicks</p>
                            <p className="text-muted-foreground">{formatSignedFloat(gain.clicks_delta_pct)} ? {formatSignedInt(gain.impressions_delta_abs)} impressions</p>
                          </div>
                        </div>
                      </div>
                    ))}
                  </div>
                )}
              </div>

              <div className="rounded-xl border border-border/60 bg-background/70 p-4">
                <p className="text-sm font-medium text-foreground">Measurement status</p>
                <div className="mt-3 space-y-3 text-sm text-muted-foreground">
                  <div className="rounded-lg border border-border/60 bg-background px-3 py-2">
                    <p className="font-medium text-foreground">{current.measured_pages_count} pages measured</p>
                    <p>These pages had enough pre-publish search traffic to compare before and after windows.</p>
                  </div>
                  <div className="rounded-lg border border-border/60 bg-background px-3 py-2">
                    <p className="font-medium text-foreground">{current.pending_measurement_count} pages still collecting</p>
                    <p>Recently published pages need a full post-publish window before they count here.</p>
                  </div>
                </div>
              </div>
            </div>
          </>
        )}
      </CardContent>
    </Card>
  )
}
