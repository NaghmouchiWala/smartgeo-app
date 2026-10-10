"use client"

import { useEffect, useCallback, useMemo, useState } from "react"
import { Button } from "@/components/ui/button"
import { Badge } from "@/components/ui/badge"
import { Card, CardContent, CardHeader, CardTitle } from "@/components/ui/card"
import { X, Loader2, ArrowRight } from "lucide-react"
import { StatusBadge } from "@/components/ui/status-badge"
import { formatActionType } from "@/lib/constants"
import type { DashboardAction } from "@/lib/action-types"
import { getAuditHistoryById, getPageAuditHistory } from "@/lib/audit-api"
import type { AuditHistorySeriesItem } from "@/lib/audit-types"
import { CompanionBadge, RecommendationConfidenceBadge, VisibleContentBadge, WritePolicyBadge } from "@/components/write-policy-badge"
import {
  proposedStatusLabelForReadiness,
  readinessTitle,
  readinessTone,
} from "@/lib/recommendation-readiness-copy"

interface ActionDrawerProps {
  action: DashboardAction | null
  isOpen: boolean
  onClose: () => void
  onApprove?: (actionId: string) => void
  onReject?: (actionId: string) => void
  onReopen?: (actionId: string) => void
  isProcessing?: boolean
}

function formatWriteTarget(value?: string | null) {
  if (!value) return null
  if (value === "manual_only") return "Manual task"
  if (value === "seo_meta") return "SEO metadata"
  if (value === "companion_seo_meta_description") return "Meta description"
  if (value === "wp_meta_description_chain") return "SEO meta description"
  if (value === "wp_title_chain") return "SEO title"
  if (value === "wp_media_alt_text") return "Image alt text"
  if (value === "structured_data") return "Structured data"
  return value
    .replaceAll("_", " ")
    .toLowerCase()
    .replace(/^\w/, (letter) => letter.toUpperCase())
}

function formatWritePolicyWarning(value?: string | null) {
  if (!value) return null
  if (/not explicitly classified/i.test(value) || /CMS write path/i.test(value)) {
    return "SmartGEO cannot publish this change until the WordPress target is confirmed."
  }
  return value
}

function formatProvider(value?: string | null) {
  if (!value) return null
  if (value === "yoast") return "Yoast SEO"
  if (value === "rankmath") return "Rank Math"
  if (value === "wordpress") return "WordPress"
  return value
    .replaceAll("_", " ")
    .toLowerCase()
    .replace(/^\w/, (letter) => letter.toUpperCase())
}

function formatFieldModified(value?: string | null) {
  if (!value) return null
  if (value === "manual_recommendation") return "Manual task"
  return value
    .replaceAll("_", " ")
    .toLowerCase()
    .replace(/^\w/, (letter) => letter.toUpperCase())
}

function formatGeoSignal(value?: string | null) {
  if (!value) return "AI visibility"
  const labels: Record<string, string> = {
    answer_first_score: "Answer-first summary",
    citation_readiness_score: "Citation readiness",
    content_depth_score: "Content depth",
    entity_coverage_score: "Entity coverage",
    evidence_score: "Evidence strength",
    freshness_score: "Freshness",
    structure_score: "Page structure",
  }
  if (labels[value]) return labels[value]
  return value
    .replace(/_score$/i, "")
    .replaceAll("_", " ")
    .toLowerCase()
    .replace(/^\w/, (letter) => letter.toUpperCase())
}

function statusLabel(value?: string) {
  if (value === "PROPOSED") return "To review"
  if (value === "APPROVED") return "Approved"
  if (value === "REJECTED") return "Rejected"
  if (value === "APPLIED") return "Published"
  return value
    ? value.replaceAll("_", " ").toLowerCase().replace(/^\w/, (letter) => letter.toUpperCase())
    : "Updated"
}

const PRODUCT_SCHEMA_STATE_LABELS: Record<string, string> = {
  ready_for_schema_review: "Ready to review",
  needs_verified_product_data: "Needs verified product data",
  existing_schema_incomplete: "Product Schema looks incomplete",
  preview_only_until_schema_publishing: "Review only until Product Schema publishing is supported",
}

const PRODUCT_SCHEMA_REASON_LABELS: Record<string, string> = {
  missing_visible_product_name: "Product name is not verified",
  missing_visible_price: "Price is not verified",
  missing_visible_currency: "Currency is not verified",
  missing_offer: "Price or availability details are missing",
  missing_product: "Product Schema is missing",
  manual_review_before_publish: "Needs Product Schema review",
  "Offer.price": "Price needs verification",
  "Offer.priceCurrency": "Currency needs verification",
  price: "Price needs verification",
  priceCurrency: "Currency needs verification",
  availability: "Availability needs verification",
  AggregateRating: "Ratings need trusted review data",
  aggregateRating: "Ratings need trusted review data",
  Review: "Reviews need trusted review data",
  review: "Reviews need trusted review data",
}

const PRODUCT_SCHEMA_FIELD_LABELS: Record<string, string> = {
  "Product.name": "Product name",
  "Product.description": "Product description",
  "Product.image": "Product image",
  "Product.brand": "Brand",
  "Offer.price": "Price",
  "Offer.priceCurrency": "Currency",
  "Offer.availability": "Availability",
  AggregateRating: "Ratings",
  aggregateRating: "Ratings",
  Review: "Reviews",
  review: "Reviews",
}

const PRODUCT_SCHEMA_EXCLUDED_REASON_LABELS: Record<string, string> = {
  "Ratings are never inferred without trusted review data.": "Left out until trusted review data is available.",
  "Reviews are never inferred without trusted review data.": "Left out until trusted review data is available.",
}

function formatProductSchemaReason(value?: string | null) {
  if (!value) return null
  return (
    PRODUCT_SCHEMA_REASON_LABELS[value] ??
    value
      .replaceAll("_", " ")
      .replaceAll(".", " ")
      .toLowerCase()
      .replace(/^\w/, (letter) => letter.toUpperCase())
  )
}

function formatProductSchemaState(value?: string | null) {
  if (!value) return PRODUCT_SCHEMA_STATE_LABELS.preview_only_until_schema_publishing
  return PRODUCT_SCHEMA_STATE_LABELS[value] ?? formatProductSchemaReason(value) ?? PRODUCT_SCHEMA_STATE_LABELS.preview_only_until_schema_publishing
}

function formatProductSchemaSummary(value?: string | null) {
  if (!value) return null
  if (/Product\/Offer JSON-LD/i.test(value)) {
    return "Review Product Schema against the product details shoppers can see."
  }
  return value
    .replace(/Product\/Offer JSON-LD/gi, "Product Schema")
    .replace(/schema/gi, "Product Schema")
}

function formatProductSchemaField(value?: string | null) {
  if (!value) return "Detail"
  return (
    PRODUCT_SCHEMA_FIELD_LABELS[value] ??
    value
      .replace(/^Product\./, "")
      .replace(/^Offer\./, "")
      .replaceAll("_", " ")
      .replaceAll(".", " ")
      .replace(/([a-z])([A-Z])/g, "$1 $2")
      .toLowerCase()
      .replace(/^\w/, (letter) => letter.toUpperCase())
  )
}

function formatProductSchemaExcludedReason(value?: string | null) {
  if (!value) return null
  return (
    PRODUCT_SCHEMA_EXCLUDED_REASON_LABELS[value] ??
    value
      .replaceAll("_", " ")
      .replaceAll(".", " ")
      .replace(/JSON-LD/gi, "search markup")
      .replace(/schema/gi, "search markup")
      .replace(/inferred/gi, "used")
  )
}

export function DashboardActionDrawer({
  action,
  isOpen,
  onClose,
  onApprove,
  onReject,
  onReopen,
  isProcessing = false,
}: ActionDrawerProps) {
  const [historyLoading, setHistoryLoading] = useState(false)
  const [historyError, setHistoryError] = useState<string | null>(null)
  const [historySeries, setHistorySeries] = useState<AuditHistorySeriesItem[] | null>(null)

  const handleEscape = useCallback(
    (e: KeyboardEvent) => {
      if (e.key === "Escape") onClose()
    },
    [onClose],
  )

  useEffect(() => {
    if (isOpen) {
      document.addEventListener("keydown", handleEscape)
      return () => document.removeEventListener("keydown", handleEscape)
    }
  }, [isOpen, handleEscape])

  useEffect(() => {
    let cancelled = false

    const loadHistory = async () => {
      if (!isOpen || (!action?.page_id && !action?.source_audit_history_id)) {
        setHistorySeries(null)
        setHistoryError(null)
        setHistoryLoading(false)
        return
      }

      setHistoryLoading(true)
      setHistoryError(null)
      try {
        const history = action.source_audit_history_id
          ? await getAuditHistoryById(action.source_audit_history_id, 3)
          : await getPageAuditHistory(action.page_id, 3)
        if (cancelled) return
        const series =
          history.series && history.series.length > 0
            ? history.series
            : history.items.map((item) => ({
                created_at: item.created_at,
                score: Number(item.score ?? 0),
                score_delta_from_previous: item.score_delta_from_previous ?? null,
                issues_count: Array.isArray(item.issues) ? item.issues.length : 0,
                actions_count: Array.isArray(item.actions) ? item.actions.length : 0,
              }))
        setHistorySeries(series)
      } catch (error) {
        if (!cancelled) {
          setHistoryError(error instanceof Error ? error.message : "Failed to load audit history")
          setHistorySeries(null)
        }
      } finally {
        if (!cancelled) {
          setHistoryLoading(false)
        }
      }
    }

    void loadHistory()

    return () => {
      cancelled = true
    }
  }, [action?.page_id, action?.source_audit_history_id, isOpen])

  const latestHistory = useMemo(
    () => (historySeries && historySeries.length > 0 ? historySeries[historySeries.length - 1] : null),
    [historySeries],
  )
  const latestScoreDelta = latestHistory?.score_delta_from_previous
  const scoreDeltaLabel =
    typeof latestScoreDelta === "number"
      ? `${latestScoreDelta > 0 ? "+" : ""}${latestScoreDelta}`
      : "-"
  const scoreDeltaTone =
    typeof latestScoreDelta === "number"
      ? latestScoreDelta > 0
        ? "text-[var(--ok)]"
        : latestScoreDelta < 0
          ? "text-[var(--bad)]"
          : "text-muted-foreground"
      : "text-muted-foreground"

  if (!isOpen || !action) return null

  const altTextItems = action.payload?.items ?? []
  const isAltTextRecommendation = action.type === "ADD_ALT_TEXT" && altTextItems.length > 0
  const hiddenAltItems = Math.max((action.payload?.count ?? altTextItems.length) - altTextItems.length, 0)
  const faqCandidates = action.payload?.faq_candidates ?? []
  const isFaqSchemaRecommendation =
    action.type === "ADD_FAQ_SCHEMA" && faqCandidates.length > 0 && !!action.payload?.jsonld
  const productSchemaPreview = action.payload?.schema_preview
  const productSchemaJsonLd = productSchemaPreview?.jsonld
  const productSchemaOffers =
    productSchemaJsonLd && typeof productSchemaJsonLd.offers === "object" && productSchemaJsonLd.offers !== null
      ? (productSchemaJsonLd.offers as Record<string, unknown>)
      : null
  const isProductSchemaRecommendation = action.type === "PRODUCT_SCHEMA_QUALITY" && Boolean(productSchemaJsonLd)
  const productSchemaState = formatProductSchemaState(productSchemaPreview?.review_state)
  const productSchemaIncludedFields = productSchemaPreview?.included_fields ?? []
  const productSchemaExcludedFields = productSchemaPreview?.excluded_fields ?? []
  const productSchemaNeedsVerification = [
    ...(productSchemaPreview?.blockers ?? []),
    ...(action.payload?.missing_schema_fields ?? []),
  ]
    .map(formatProductSchemaReason)
    .filter(Boolean) as string[]
  const productSchemaFacts = [
    productSchemaOffers?.price ? ["Price", String(productSchemaOffers.price)] : null,
    productSchemaOffers?.priceCurrency ? ["Currency", String(productSchemaOffers.priceCurrency)] : null,
    productSchemaOffers?.availability ? ["Availability", String(productSchemaOffers.availability).replace("https://schema.org/", "")] : null,
  ].filter(Boolean) as Array<[string, string]>
  const rawWriteTarget = action.write_policy?.write_target
  const fieldModifiedLabel = formatFieldModified(action.field_modified)
  const readiness = action.execution_readiness
  const readinessBucket = readiness?.bucket
  const writeTargetLabel =
    readinessBucket === "NEEDS_SETUP" && rawWriteTarget === "manual_only"
      ? "Not matched yet"
      : formatWriteTarget(rawWriteTarget)
  const providerLabel = formatProvider(action.write_policy?.provider)
  const writeWarningLabel =
    readinessBucket === "MANUAL_WORK"
      ? "This stays as manual work; SmartGEO will not publish it automatically."
      : formatWritePolicyWarning(action.write_policy?.warning)
  const draftQualityPercent =
    typeof action.payload?.candidate_score === "number"
      ? Math.round(Math.max(0, Math.min(1, action.payload.candidate_score)) * 100)
      : null
  const canApproveForPublishReview = action.status === "PROPOSED" && readinessBucket === "NEEDS_APPROVAL"
  const canDismiss = action.status === "PROPOSED" && readinessBucket !== "NEEDS_APPROVAL"
  const proposedReadinessStatusLabel = proposedStatusLabelForReadiness(
    action.status,
    readinessBucket,
    readiness?.label,
  )

  return (
    <>
      <div className="fixed inset-0 bg-[rgb(0_0_0/0.72)] z-40 transition-opacity" onClick={onClose} />

      <div className="fixed right-0 top-0 bottom-0 w-full max-w-lg bg-[var(--s-raised-hi)] border-l border-hair-2 shadow-lg z-50 overflow-y-auto animate-slide-in-right">
        <div className="sticky top-0 bg-[var(--s-raised-hi)] border-b border-hair p-6 flex items-center justify-between">
          <div>
            <h2 className="text-xl font-bold">Change details</h2>
            <p className="text-sm text-muted-foreground mt-1">{formatActionType(action.type)}</p>
          </div>
          <button
            onClick={onClose}
            className="p-2 rounded-lg text-ink-2 transition-colors duration-[240ms] ease-[var(--e-out-quart)] hover:bg-[rgb(var(--c-fg)/0.08)] hover:text-[var(--ink-1)]"
            aria-label="Close action drawer"
          >
            <X className="h-5 w-5" />
          </button>
        </div>

        <div className="p-6 space-y-6">
          <div className="grid grid-cols-2 gap-4">
            <Card>
              <CardHeader className="pb-2">
                <CardTitle className="text-xs font-medium text-muted-foreground uppercase">Status</CardTitle>
              </CardHeader>
              <CardContent>
                <StatusBadge status={action.status} label={proposedReadinessStatusLabel} />
              </CardContent>
            </Card>

            <Card>
              <CardHeader className="pb-2">
                <CardTitle className="text-xs font-medium text-muted-foreground uppercase">Priority Score</CardTitle>
              </CardHeader>
              <CardContent>
                <div className="text-2xl font-bold font-data">{action.priority_score}</div>
              </CardContent>
            </Card>
          </div>

          <div>
            <label className="text-sm font-medium text-muted-foreground uppercase">URL</label>
            <p className="mt-2 p-3 bg-[var(--s-sunken)] rounded-lg font-data text-sm break-all text-ink-2">{action.url}</p>
          </div>

          {readiness ? (
            <div>
              <label className="text-sm font-medium text-muted-foreground uppercase">Work queue</label>
              <div className="mt-2 rounded-lg border border-border bg-[var(--s-card)] p-3 space-y-2">
                <div className="flex flex-wrap items-center gap-2">
                  <Badge variant="outline" className={readinessTone(readinessBucket)}>
                    {readiness.label || readinessTitle(readinessBucket)}
                  </Badge>
                  {readiness.measurement_ready ? (
                    <Badge variant="outline" className="tone-ok">
                      Search Console baseline available
                    </Badge>
                  ) : null}
                </div>
                {readiness.detail ? (
                  <p className="text-sm text-muted-foreground leading-relaxed">{readiness.detail}</p>
                ) : null}
                {readiness.next_step ? (
                  <p className="text-xs text-muted-foreground">
                    Next step: <span className="font-medium text-foreground">{readiness.next_step}</span>
                  </p>
                ) : null}
              </div>
            </div>
          ) : null}

          {action.gsc_metrics && (
            <div>
              <label className="text-sm font-medium text-muted-foreground uppercase">Search Console metrics</label>
              <div className="mt-2 grid grid-cols-3 gap-2">
                <Card>
                  <CardHeader className="pb-2">
                    <CardTitle className="text-xs text-muted-foreground">Clicks</CardTitle>
                  </CardHeader>
                  <CardContent>
                    <div className="text-lg font-bold font-data">{action.gsc_metrics.clicks ?? "\u2014"}</div>
                  </CardContent>
                </Card>
                <Card>
                  <CardHeader className="pb-2">
                    <CardTitle className="text-xs text-muted-foreground">Impressions</CardTitle>
                  </CardHeader>
                  <CardContent>
                    <div className="text-lg font-bold font-data">{action.gsc_metrics.impressions ?? "\u2014"}</div>
                  </CardContent>
                </Card>
                <Card>
                  <CardHeader className="pb-2">
                    <CardTitle className="text-xs text-muted-foreground">Position</CardTitle>
                  </CardHeader>
                  <CardContent>
                    <div className="text-lg font-bold font-data">
                      {typeof action.gsc_metrics.position === "number" ? action.gsc_metrics.position.toFixed(1) : "\u2014"}
                    </div>
                  </CardContent>
                </Card>
              </div>
            </div>
          )}

          {action.rationale && (
            <div>
              <label className="text-sm font-medium text-muted-foreground uppercase">Rationale</label>
              <p className="mt-2 p-3 bg-[var(--s-card)] rounded-lg text-sm leading-relaxed text-ink-2">{action.rationale}</p>
            </div>
          )}

          {(action.page_type || action.recommendation_confidence || action.problem_summary || action.value_summary || fieldModifiedLabel || action.needs_reaudit) && (
            <div>
              <label className="text-sm font-medium text-muted-foreground uppercase">Recommendation quality</label>
              <div className="mt-2 rounded-lg border border-border bg-[var(--s-card)] p-3 space-y-3">
                <div className="flex flex-wrap items-center gap-2">
                  {action.page_type ? <Badge variant="outline">Page type: {action.page_type}</Badge> : null}
                  <RecommendationConfidenceBadge confidence={action.recommendation_confidence} />
                  {draftQualityPercent !== null ? (
                    <Badge variant="outline">Draft quality {draftQualityPercent}%</Badge>
                  ) : null}
                  {action.needs_reaudit ? (
                    <Badge variant="secondary" className="tone-warn">
                      Re-audit recommended
                    </Badge>
                  ) : null}
                </div>
                {action.problem_summary ? (
                  <p className="text-xs text-muted-foreground">
                    Problem: {action.problem_summary}
                  </p>
                ) : null}
                {action.value_summary ? (
                  <p className="text-xs text-muted-foreground">
                    Value: {isProductSchemaRecommendation ? formatProductSchemaSummary(action.value_summary) : action.value_summary}
                  </p>
                ) : null}
                {fieldModifiedLabel ? (
                  <p className="text-xs text-muted-foreground">
                    Area: {fieldModifiedLabel}
                  </p>
                ) : null}
              </div>
            </div>
          )}

          <div>
            <label className="text-sm font-medium text-muted-foreground uppercase">Latest audit delta</label>
            <div className="mt-2 rounded-lg border border-border bg-[var(--s-card)] p-3 space-y-3">
              {historyLoading ? (
                <div className="space-y-2">
                  <div className="h-4 w-28 animate-pulse rounded bg-muted" />
                  <div className="h-10 w-full animate-pulse rounded bg-muted" />
                </div>
              ) : historyError ? (
                <p className="text-xs text-muted-foreground">{historyError}</p>
              ) : latestHistory ? (
                <>
                  <div className="flex flex-wrap items-center gap-2">
                    <Badge variant="outline">Score {latestHistory.score}</Badge>
                    <Badge
                      variant="secondary"
                      className={`border ${
                        latestScoreDelta === null || latestScoreDelta === undefined
                          ? "tone-neutral"
                          : latestScoreDelta > 0
                            ? "tone-ok"
                            : latestScoreDelta < 0
                              ? "tone-bad"
                              : "tone-neutral"
                      }`}
                    >
                      Delta {scoreDeltaLabel}
                    </Badge>
                  </div>
                  <div className="grid grid-cols-2 gap-2 text-xs">
                    <div className="rounded-md border border-hair bg-[var(--s-sunken)] p-2">
                      <p className="font-medium uppercase tracking-wide text-muted-foreground">Issues</p>
                      <p className="mt-1 font-data text-lg">{latestHistory.issues_count}</p>
                    </div>
                    <div className="rounded-md border border-hair bg-[var(--s-sunken)] p-2">
                      <p className="font-medium uppercase tracking-wide text-muted-foreground">Actions</p>
                      <p className="mt-1 font-data text-lg">{latestHistory.actions_count}</p>
                    </div>
                  </div>
                  <p className={`text-xs ${scoreDeltaTone}`}>
                    Latest snapshot from {new Date(latestHistory.created_at).toLocaleString()}.
                  </p>
                </>
              ) : (
                <p className="text-xs text-muted-foreground">No audit history available for this page yet.</p>
              )}
            </div>
          </div>

          {action.write_policy && (
            <div>
              <label className="text-sm font-medium text-muted-foreground uppercase">
                {readinessBucket === "MANUAL_WORK" ? "Publish path" : "WordPress target"}
              </label>
              <div className="mt-2 rounded-lg border border-border bg-[var(--s-card)] p-3 space-y-2">
                <div className="flex flex-wrap items-center gap-2">
                  <WritePolicyBadge mode={action.write_policy.mode} />
                  {providerLabel ? (
                    <Badge variant="outline">{providerLabel}</Badge>
                  ) : null}
                  {action.write_policy.mode === "companion_enhanced" ? <CompanionBadge /> : null}
                  {action.write_policy.applies_to_visible_content ? <VisibleContentBadge /> : null}
                </div>
                {writeTargetLabel ? (
                  <p className="text-xs text-muted-foreground">
                    Applies to: {writeTargetLabel}
                  </p>
                ) : null}
                {action.write_policy.applies_to_visible_content ? <p className="text-xs text-[var(--warn)]">This could change visible page content, not only SEO settings.</p> : null}
                {writeWarningLabel ? (
                  <p className="text-xs text-muted-foreground">{writeWarningLabel}</p>
                ) : null}
              </div>
            </div>
          )}

          {action.source === "geo_analyzer" && action.geo_score_context ? (
            <div>
              <label className="text-sm font-medium text-muted-foreground uppercase">AI visibility context</label>
              <div className="mt-2 rounded-lg border border-[var(--warn-line)] bg-[var(--warn-bg)] p-3">
                <p className="text-xs text-muted-foreground">
                  Main signal: <span className="font-medium text-foreground">{formatGeoSignal(action.geo_score_context.score_key)}</span>
                </p>
                <p className="text-xs text-muted-foreground mt-1">
                  Current score: <span className="font-data tabular-nums">{Math.round((action.geo_score_context.score_value ?? 0) * 100)}%</span>{" "}
                  - Target: <span className="font-data tabular-nums">{Math.round((action.geo_score_context.threshold ?? 0) * 100)}%</span>
                </p>
                <p className="text-xs text-muted-foreground mt-1">
                  Overall GEO score: <span className="font-data tabular-nums">{action.geo_score_context.geo_total ?? 0}/100</span>
                </p>
              </div>
            </div>
          ) : null}

          {isAltTextRecommendation && action.payload ? (
            <div className="space-y-3">
              <label className="text-sm font-medium text-muted-foreground uppercase">Alt Text Review</label>
              <div className="rounded-lg border border-border bg-[var(--s-card)] p-3 space-y-3">
                <div className="flex flex-wrap items-center gap-2">
                  <StatusBadge
                    status={action.payload.manual_only ? "PROPOSED" : "APPROVED"}
                    label={action.payload.manual_only ? "Manual task" : null}
                  />
                  <span className="text-xs text-muted-foreground">
                    {action.payload.manual_only ? "Manual wording needed" : "Media target matched; final preview required"}
                  </span>
                </div>
                {action.payload.summary ? <p className="text-sm text-muted-foreground leading-relaxed">{action.payload.summary}</p> : null}
                <div className="space-y-2">
                  {altTextItems.map((item, index) => (
                    <div key={`${item.image_index ?? index}-${item.img_src ?? index}`} className="rounded-md border border-hair bg-[var(--s-sunken)] p-3">
                      <div className="flex items-center justify-between gap-2">
                        <p className="text-xs font-medium uppercase text-muted-foreground">
                          Image #{typeof item.image_index === "number" ? item.image_index + 1 : index + 1}
                        </p>
                        {item.suggested_alt ? (
                          <span className="text-[10px] font-semibold uppercase tracking-wide text-[var(--ok)]">Suggestion available</span>
                        ) : (
                          <span className="text-[10px] font-semibold uppercase tracking-wide text-[var(--warn)]">Manual wording needed</span>
                        )}
                      </div>
                      <div className="mt-2 space-y-1 text-xs leading-relaxed">
                        {item.img_src ? <p><span className="font-medium text-muted-foreground">Image:</span> <span className="font-data break-all">{item.img_src}</span></p> : null}
                        {item.link_href ? <p><span className="font-medium text-muted-foreground">Link:</span> <span className="font-data break-all">{item.link_href}</span></p> : null}
                        <p><span className="font-medium text-muted-foreground">Current alt:</span> {item.img_alt || "Empty"}</p>
                        {item.anchor_text ? <p><span className="font-medium text-muted-foreground">Anchor text:</span> {item.anchor_text}</p> : null}
                        {item.context_text ? <p><span className="font-medium text-muted-foreground">Context:</span> {item.context_text}</p> : null}
                        {item.suggested_alt ? <p><span className="font-medium text-muted-foreground">Suggested alt:</span> {item.suggested_alt}</p> : null}
                      </div>
                    </div>
                  ))}
                </div>
                {hiddenAltItems > 0 ? <p className="text-xs text-muted-foreground">And {hiddenAltItems} more affected image{hiddenAltItems > 1 ? "s" : ""}.</p> : null}
              </div>
            </div>
          ) : null}

          {isFaqSchemaRecommendation && action.payload ? (
            <div className="space-y-3">
              <label className="text-sm font-medium text-muted-foreground uppercase">FAQ Draft</label>
              <div className="rounded-lg border border-border bg-[var(--s-card)] p-3 space-y-3">
                <div className="flex flex-wrap items-center gap-2">
                  <StatusBadge status="PROPOSED" label="Manual task" />
                  <span className="text-xs text-muted-foreground">Manual update required</span>
                </div>
                {action.payload.summary ? <p className="text-sm text-muted-foreground leading-relaxed">{action.payload.summary}</p> : null}
                <div className="space-y-2">
                  {faqCandidates.map((item, index) => (
                    <div key={`${index}-${item.question ?? "faq"}`} className="rounded-md border border-hair bg-[var(--s-sunken)] p-3">
                      <p className="text-xs font-medium uppercase text-muted-foreground">FAQ #{index + 1}</p>
                      <div className="mt-2 space-y-2 text-xs leading-relaxed">
                        <p><span className="font-medium text-muted-foreground">Question:</span> {item.question}</p>
                        <p><span className="font-medium text-muted-foreground">Answer:</span> {item.answer}</p>
                        {item.evidence_excerpt ? <p><span className="font-medium text-muted-foreground">Evidence:</span> {item.evidence_excerpt}</p> : null}
                      </div>
                    </div>
                  ))}
                </div>
                {action.payload.jsonld ? (
                  <div className="space-y-2">
                    <p className="text-xs font-medium uppercase text-muted-foreground">Structured data preview</p>
                    <pre className="overflow-x-auto rounded-md border border-hair bg-[var(--s-sunken)] p-3 font-data text-xs leading-relaxed text-[var(--ok)]">
                      {JSON.stringify(action.payload.jsonld, null, 2)}
                    </pre>
                  </div>
                ) : null}
              </div>
            </div>
          ) : null}

          {isProductSchemaRecommendation && action.payload ? (
            <div className="space-y-3">
              <label className="text-sm font-medium text-muted-foreground uppercase">Product Schema review</label>
              <div className="rounded-lg border border-[var(--warn-line)] bg-[var(--warn-bg)] p-3 space-y-3">
                <div className="flex flex-wrap items-center gap-2">
                  <StatusBadge status="PROPOSED" label="Product Schema preview" />
                  <Badge variant="outline" className="tone-warn">
                    Review only
                  </Badge>
                  <span className="text-xs text-muted-foreground">{productSchemaState}</span>
                </div>
                {action.payload.summary ? (
                  <p className="text-sm text-muted-foreground leading-relaxed">{formatProductSchemaSummary(action.payload.summary)}</p>
                ) : null}
                {productSchemaFacts.length > 0 ? (
                  <div className="grid grid-cols-3 gap-2">
                    {productSchemaFacts.map(([label, value]) => (
                      <div key={label} className="rounded-md border border-hair bg-[var(--s-sunken)] p-2">
                        <p className="text-[10px] font-medium uppercase text-muted-foreground">{label}</p>
                        <p className="mt-1 truncate font-data text-sm font-semibold" title={value}>
                          {value}
                        </p>
                      </div>
                    ))}
                  </div>
                ) : null}
                {productSchemaIncludedFields.length > 0 ? (
                  <div className="rounded-md border border-hair bg-[var(--s-sunken)] p-2">
                    <p className="text-[10px] font-medium uppercase text-muted-foreground">Used in this check</p>
                    <div className="mt-2 flex flex-wrap gap-1.5">
                      {productSchemaIncludedFields.map((field) => (
                        <Badge key={field} variant="outline" className="tone-ok">
                          {formatProductSchemaField(field)}
                        </Badge>
                      ))}
                    </div>
                  </div>
                ) : null}
                {productSchemaNeedsVerification.length > 0 ? (
                  <div className="rounded-md border border-[var(--warn-line)] bg-[var(--s-sunken)] p-2">
                    <p className="text-[10px] font-medium uppercase text-muted-foreground">Needs verification</p>
                    <ul className="mt-1 list-disc space-y-1 pl-4 text-xs text-muted-foreground">
                      {Array.from(new Set(productSchemaNeedsVerification)).map((reason) => (
                        <li key={reason}>{reason}</li>
                      ))}
                    </ul>
                  </div>
                ) : null}
                {productSchemaExcludedFields.length > 0 ? (
                  <div className="rounded-md border border-hair bg-[var(--s-sunken)] p-2">
                    <p className="text-[10px] font-medium uppercase text-muted-foreground">Left out until verified</p>
                    <div className="mt-2 space-y-1.5">
                      {productSchemaExcludedFields.slice(0, 8).map((item) => (
                        <div key={`${item.field ?? "field"}-${item.reason ?? ""}`} className="text-xs text-muted-foreground">
                          <span className="font-medium text-foreground">{formatProductSchemaField(item.field)}</span>
                          {item.reason ? <span> - {formatProductSchemaExcludedReason(item.reason)}</span> : null}
                        </div>
                      ))}
                      {productSchemaExcludedFields.length > 8 ? (
                        <p className="text-xs text-muted-foreground">
                          {productSchemaExcludedFields.length - 8} more excluded fields
                        </p>
                      ) : null}
                    </div>
                  </div>
                ) : null}
                <details className="rounded-md border border-hair bg-[var(--s-sunken)] p-2">
                  <summary className="cursor-pointer text-xs font-medium uppercase text-muted-foreground">
                    Product Schema preview
                  </summary>
                  <pre className="mt-2 max-h-72 overflow-auto rounded-md border border-hair bg-[var(--s-sunken)] p-3 font-data text-xs leading-relaxed text-[var(--ok)]">
                    {JSON.stringify(productSchemaJsonLd, null, 2)}
                  </pre>
                </details>
                <p className="text-xs text-[var(--warn)]">
                  Nothing is changed here. Product Schema publishing is not enabled from this workflow.
                </p>
              </div>
            </div>
          ) : null}

          {action.payload && !isAltTextRecommendation && !isFaqSchemaRecommendation && !isProductSchemaRecommendation && (action.payload.current || action.payload.proposed) && (
            <div className="space-y-3">
              <label className="text-sm font-medium text-muted-foreground uppercase">Changes</label>
              {action.payload.current && action.payload.proposed ? (
                <div className="rounded-lg border border-hair overflow-hidden">
                  <div className="bg-[var(--bad-bg)] border-b border-hair p-3">
                    <div className="flex items-center gap-2 mb-1.5">
                      <span className="text-[10px] font-bold uppercase tracking-wider text-[var(--bad)] border border-[var(--bad-line)] px-1.5 py-0.5 rounded">Current</span>
                    </div>
                    <p className="text-xs font-data text-[var(--bad)] whitespace-pre-wrap break-all leading-relaxed">
                      {action.payload.current}
                    </p>
                  </div>
                  <div className="flex items-center justify-center py-1 bg-[var(--s-card)]">
                    <ArrowRight className="h-3 w-3 text-ink-3" />
                  </div>
                  <div className="bg-[var(--ok-bg)] p-3">
                    <div className="flex items-center gap-2 mb-1.5">
                      <span className="text-[10px] font-bold uppercase tracking-wider text-[var(--ok)] border border-[var(--ok-line)] px-1.5 py-0.5 rounded">Proposed</span>
                    </div>
                    <p className="text-xs font-data text-[var(--ok)] whitespace-pre-wrap break-all leading-relaxed">
                      {action.payload.proposed}
                    </p>
                  </div>
                </div>
              ) : (
                <div className="rounded-lg border border-[rgb(var(--c-chrome)/0.2)] bg-[rgb(var(--c-chrome)/0.04)] p-3">
                  <div className="flex items-center gap-2 mb-1.5">
                    <span className="text-[10px] font-bold uppercase tracking-wider text-chrome border border-[rgb(var(--c-chrome)/0.28)] px-1.5 py-0.5 rounded">
                      {action.payload.proposed ? "Proposed" : "Current"}
                    </span>
                  </div>
                  <p className="text-xs font-data text-ink-2 whitespace-pre-wrap break-all leading-relaxed">
                    {action.payload.proposed || action.payload.current}
                  </p>
                </div>
              )}
            </div>
          )}

          <div className="grid grid-cols-2 gap-4 text-xs text-muted-foreground">
            <div>
              <p className="font-medium uppercase mb-1">Created</p>
              <p>{new Date(action.created_at).toLocaleString()}</p>
            </div>
            <div>
              <p className="font-medium uppercase mb-1">Updated</p>
              <p>{new Date(action.updated_at).toLocaleString()}</p>
            </div>
          </div>

          <div className="flex gap-3 pt-4 border-t border-border">
            {canApproveForPublishReview ? (
              <>
                <Button onClick={() => onApprove?.(action.id)} className="flex-1" disabled={!onApprove || isProcessing}>
                  {isProcessing ? <Loader2 className="h-4 w-4 animate-spin mr-2" /> : null}
                  Approve for final preview
                </Button>
                <Button onClick={() => onReject?.(action.id)} variant="outline" className="flex-1 border-[var(--bad-line)] text-[var(--bad)] hover:border-[var(--bad-line)] hover:bg-[var(--bad-bg)] hover:text-[var(--bad)]" disabled={!onReject || isProcessing}>
                  Reject
                </Button>
              </>
            ) : null}
            {canDismiss ? (
              <div className="w-full space-y-3">
                <p className="text-xs text-muted-foreground">
                  This recommendation is not eligible for Publish approval from this view.
                </p>
                <Button onClick={() => onReject?.(action.id)} variant="outline" className="w-full border-[var(--bad-line)] text-[var(--bad)] hover:border-[var(--bad-line)] hover:bg-[var(--bad-bg)] hover:text-[var(--bad)]" disabled={!onReject || isProcessing}>
                  {isProcessing ? <Loader2 className="h-4 w-4 animate-spin mr-2" /> : null}
                  Dismiss recommendation
                </Button>
              </div>
            ) : null}
            {action.status !== "PROPOSED" ? (
              <div className="w-full space-y-3">
                <p className="text-xs text-muted-foreground py-2">Status: {statusLabel(action.status)}.</p>
                {action.status === "APPROVED" || action.status === "REJECTED" ? (
                  <Button
                    onClick={() => onReopen?.(action.id)}
                    variant="outline"
                    className="w-full"
                    disabled={!onReopen || isProcessing}
                  >
                    {isProcessing ? <Loader2 className="h-4 w-4 animate-spin mr-2" /> : null}
                    {action.status === "APPROVED" ? "Remove approval" : "Reopen recommendation"}
                  </Button>
                ) : null}
              </div>
            ) : null}
          </div>
        </div>
      </div>
    </>
  )
}

