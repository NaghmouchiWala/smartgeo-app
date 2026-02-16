"use client"

import { useState, useCallback } from "react"
import { Card, CardContent, CardHeader, CardTitle } from "@/components/ui/card"
import { Button } from "@/components/ui/button"
import { Input } from "@/components/ui/input"
import { Label } from "@/components/ui/label"
import { Switch } from "@/components/ui/switch"
import { Badge } from "@/components/ui/badge"
import { Select, SelectContent, SelectItem, SelectTrigger, SelectValue } from "@/components/ui/select"
import { Loader2, X, Play, RotateCcw } from "lucide-react"
import type { CreateCrawlJobPayload, CrawlStrategy } from "@/lib/crawl-types"
import { DEFAULT_CRAWL_FORM } from "@/lib/crawl-types"

interface StartScanFormProps {
  onSubmit: (payload: CreateCrawlJobPayload) => Promise<void>
  isSubmitting: boolean
  hasActiveJob?: boolean
  hasCancellingJob?: boolean
}

export function StartScanForm({
  onSubmit,
  isSubmitting,
  hasActiveJob = false,
  hasCancellingJob = false,
}: StartScanFormProps) {
  const [form, setForm] = useState<CreateCrawlJobPayload>({ ...DEFAULT_CRAWL_FORM })
  const [chipInput, setChipInput] = useState("")
  const [errors, setErrors] = useState<Record<string, string>>({})
  const isSitemapOnlyStrategy = form.strategy === "SITEMAP_ONLY"
  const usesPlanMaxUrls = form.max_urls_total === null
  const strategyHelp = isSitemapOnlyStrategy
    ? "Fast scan from sitemap URLs only. No crawl discovery."
    : "Balanced mode: starts with sitemap and discovers extra pages by crawling."

  const validate = useCallback((): boolean => {
    const e: Record<string, string> = {}
    if (form.max_urls_total !== null && (form.max_urls_total < 10 || form.max_urls_total > 100000)) {
      e.max_urls_total = "Must be between 10 and 100,000"
    }
    if (form.max_depth < 0 || form.max_depth > 10) {
      e.max_depth = "Must be between 0 and 10"
    }
    if (form.concurrency !== null && (form.concurrency < 1 || form.concurrency > 20)) {
      e.concurrency = "Must be between 1 and 20"
    }
    if (
      form.strategy !== "SITEMAP_ONLY" &&
      form.crawl_discovery_budget_ratio !== null &&
      (form.crawl_discovery_budget_ratio < 0 || form.crawl_discovery_budget_ratio > 1)
    ) {
      e.crawl_discovery_budget_ratio = "Must be between 0 and 1"
    }
    if (form.params_policy.pagination_max < 1 || form.params_policy.pagination_max > 100) {
      e.pagination_max = "Must be between 1 and 100"
    }
    setErrors(e)
    return Object.keys(e).length === 0
  }, [form])

  const handleSubmit = async () => {
    if (!validate()) return
    await onSubmit(form)
  }

  const handleReset = () => {
    setForm({ ...DEFAULT_CRAWL_FORM })
    setErrors({})
  }

  const addChip = () => {
    const val = chipInput.trim()
    if (val && !form.params_policy.allow_params.includes(val)) {
      setForm((prev) => ({
        ...prev,
        params_policy: {
          ...prev.params_policy,
          allow_params: [...prev.params_policy.allow_params, val],
        },
      }))
    }
    setChipInput("")
  }

  const removeChip = (param: string) => {
    setForm((prev) => ({
      ...prev,
      params_policy: {
        ...prev.params_policy,
        allow_params: prev.params_policy.allow_params.filter((p) => p !== param),
      },
    }))
  }

  return (
    <Card>
      <CardHeader className="pb-4">
        <CardTitle className="text-base font-semibold">Start Scan</CardTitle>
      </CardHeader>
      <CardContent>
        <div className="grid grid-cols-1 md:grid-cols-2 lg:grid-cols-4 gap-4">
          {/* Strategy */}
          <div className="space-y-2">
            <Label className="text-xs font-medium text-muted-foreground uppercase">Strategy</Label>
            <Select
              value={form.strategy}
              onValueChange={(v) =>
                setForm((prev) => {
                  const strategy = v as CrawlStrategy
                  const sitemapOnly = strategy === "SITEMAP_ONLY"
                  return {
                    ...prev,
                    strategy,
                    sitemap_only: sitemapOnly,
                    crawl_discovery_budget_ratio: sitemapOnly ? null : prev.crawl_discovery_budget_ratio,
                  }
                })
              }
            >
              <SelectTrigger>
                <SelectValue />
              </SelectTrigger>
              <SelectContent>
                <SelectItem value="HYBRID">Hybrid</SelectItem>
                <SelectItem value="SITEMAP_ONLY">Sitemap Only</SelectItem>
              </SelectContent>
            </Select>
            <p className="text-xs text-muted-foreground">{strategyHelp}</p>
          </div>

          {/* Max URLs */}
          <div className="space-y-2">
            <Label className="text-xs font-medium text-muted-foreground uppercase">Max URLs</Label>
            <div className="space-y-2">
              <Select
                value={usesPlanMaxUrls ? "all_site" : "custom"}
                onValueChange={(value) =>
                  setForm((prev) => ({
                    ...prev,
                    max_urls_total: value === "all_site" ? null : (prev.max_urls_total ?? 100),
                  }))
                }
              >
                <SelectTrigger>
                  <SelectValue />
                </SelectTrigger>
                <SelectContent>
                  <SelectItem value="all_site">All site (plan limit)</SelectItem>
                  <SelectItem value="custom">Custom URL limit</SelectItem>
                </SelectContent>
              </Select>
              {!usesPlanMaxUrls && (
                <Input
                  type="number"
                  min={10}
                  max={100000}
                  placeholder="e.g. 500"
                  value={form.max_urls_total ?? ""}
                  onChange={(e) =>
                    setForm((prev) => ({
                      ...prev,
                      max_urls_total: e.target.value ? Number(e.target.value) : null,
                    }))
                  }
                />
              )}
            </div>
            <p className="text-xs text-muted-foreground">
              {usesPlanMaxUrls
                ? "Scans as many URLs as your current plan allows."
                : "Set a hard cap for this scan."}
            </p>
            {errors.max_urls_total && (
              <p className="text-xs text-destructive">{errors.max_urls_total}</p>
            )}
          </div>

          {/* Max Depth */}
          {!isSitemapOnlyStrategy && (
            <div className="space-y-2">
              <Label className="text-xs font-medium text-muted-foreground uppercase">Max Depth</Label>
              <Input
                type="number"
                min={0}
                max={10}
                value={form.max_depth}
                onChange={(e) =>
                  setForm((prev) => ({ ...prev, max_depth: Number(e.target.value) }))
                }
              />
              {errors.max_depth && (
                <p className="text-xs text-destructive">{errors.max_depth}</p>
              )}
            </div>
          )}

          {/* Concurrency */}
          <div className="space-y-2">
            <Label className="text-xs font-medium text-muted-foreground uppercase">Concurrency</Label>
            <Input
              type="number"
              min={1}
              max={20}
              placeholder="Auto"
              value={form.concurrency ?? ""}
              onChange={(e) =>
                setForm((prev) => ({
                  ...prev,
                  concurrency: e.target.value ? Number(e.target.value) : null,
                }))
              }
            />
            {errors.concurrency && (
              <p className="text-xs text-destructive">{errors.concurrency}</p>
            )}
          </div>

          {/* Discovery Budget Ratio */}
          {!isSitemapOnlyStrategy && (
            <div className="space-y-2">
              <Label className="text-xs font-medium text-muted-foreground uppercase">Discovery Budget</Label>
              <Input
                type="number"
                min={0}
                max={1}
                step="0.1"
                placeholder="Auto"
                value={form.crawl_discovery_budget_ratio ?? ""}
                onChange={(e) =>
                  setForm((prev) => ({
                    ...prev,
                    crawl_discovery_budget_ratio: e.target.value ? Number(e.target.value) : null,
                  }))
                }
              />
              {errors.crawl_discovery_budget_ratio && (
                <p className="text-xs text-destructive">{errors.crawl_discovery_budget_ratio}</p>
              )}
            </div>
          )}

          {/* Pagination Max */}
          <div className="space-y-2">
            <Label className="text-xs font-medium text-muted-foreground uppercase">Pagination Max</Label>
            <Input
              type="number"
              min={1}
              max={100}
              value={form.params_policy.pagination_max}
              onChange={(e) =>
                setForm((prev) => ({
                  ...prev,
                  params_policy: {
                    ...prev.params_policy,
                    pagination_max: Number(e.target.value),
                  },
                }))
              }
            />
            {errors.pagination_max && (
              <p className="text-xs text-destructive">{errors.pagination_max}</p>
            )}
          </div>

          {/* Switches */}
          <div className="space-y-3 lg:col-span-2">
            <Label className="text-xs font-medium text-muted-foreground uppercase">Options</Label>
            <div className="flex flex-wrap gap-x-6 gap-y-3">
              <label className="flex items-center gap-2 text-sm">
                <Switch
                  checked={form.allow_subdomains}
                  onCheckedChange={(v) => setForm((prev) => ({ ...prev, allow_subdomains: v }))}
                />
                <span>Subdomains</span>
              </label>
              <label className="flex items-center gap-2 text-sm">
                <Switch
                  checked={form.respect_robots}
                  onCheckedChange={(v) => setForm((prev) => ({ ...prev, respect_robots: v }))}
                />
                <span>Robots.txt</span>
              </label>
            </div>
          </div>
        </div>

        {/* Params Allowlist Chips */}
        <div className="mt-4 space-y-2">
          <Label className="text-xs font-medium text-muted-foreground uppercase">URL Parameters (Allowlist)</Label>
          <div className="flex flex-wrap items-center gap-2">
            {form.params_policy.allow_params.map((p) => (
              <Badge key={p} variant="secondary" className="gap-1 text-xs">
                {p}
                <button
                  type="button"
                  onClick={() => removeChip(p)}
                  className="ml-0.5 hover:text-destructive"
                >
                  <X className="h-3 w-3" />
                  <span className="sr-only">Remove {p}</span>
                </button>
              </Badge>
            ))}
            <Input
              className="w-28 h-7 text-xs"
              placeholder="Add param"
              value={chipInput}
              onChange={(e) => setChipInput(e.target.value)}
              onKeyDown={(e) => {
                if (e.key === "Enter") {
                  e.preventDefault()
                  addChip()
                }
              }}
            />
          </div>
        </div>

        {/* Actions */}
        <div className="flex items-center gap-3 mt-6 pt-4 border-t border-border">
          <Button onClick={handleSubmit} disabled={isSubmitting || hasActiveJob}>
            {isSubmitting ? (
              <Loader2 className="h-4 w-4 animate-spin mr-2" />
            ) : (
              <Play className="h-4 w-4 mr-2" />
            )}
            Start Scan
          </Button>
          <Button variant="outline" onClick={handleReset} disabled={isSubmitting}>
            <RotateCcw className="h-4 w-4 mr-2" />
            Reset
          </Button>
          {hasActiveJob && (
            <p className="text-xs text-muted-foreground">
              {hasCancellingJob
                ? "Cancellation in progress. Please wait for job shutdown."
                : "A scan is already running for this project."}
            </p>
          )}
        </div>
      </CardContent>
    </Card>
  )
}
