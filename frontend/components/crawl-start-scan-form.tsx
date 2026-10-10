"use client"

import { useState, useCallback } from "react"
import { Card, CardContent, CardHeader, CardTitle } from "@/components/ui/card"
import { Button } from "@/components/ui/button"
import { Input } from "@/components/ui/input"
import { Label } from "@/components/ui/label"
import { Switch } from "@/components/ui/switch"
import { Badge } from "@/components/ui/badge"
import { Select, SelectContent, SelectItem, SelectTrigger, SelectValue } from "@/components/ui/select"
import { Loader2, X, Play, RotateCcw, Zap, Search, Settings2, ChevronDown, ChevronUp } from "lucide-react"
import type { CreateCrawlJobPayload, CrawlStrategy, DiscoveryMode } from "@/lib/crawl-types"
import { DEFAULT_CRAWL_FORM } from "@/lib/crawl-types"

interface StartScanFormProps {
  onSubmit: (payload: CreateCrawlJobPayload) => Promise<void>
  isSubmitting: boolean
  hasActiveJob?: boolean
  hasCancellingJob?: boolean
}

type ScanMode = "QUICK" | "DEEP" | "CUSTOM"

export function StartScanForm({
  onSubmit,
  isSubmitting,
  hasActiveJob = false,
  hasCancellingJob = false,
}: StartScanFormProps) {
  const [form, setForm] = useState<CreateCrawlJobPayload>({ ...DEFAULT_CRAWL_FORM })
  const [scanMode, setScanMode] = useState<ScanMode>("DEEP")
  const [showAdvanced, setShowAdvanced] = useState(false)
  const [chipInput, setChipInput] = useState("")
  const [errors, setErrors] = useState<Record<string, string>>({})

  const isSitemapOnlyStrategy = form.strategy === "SITEMAP_ONLY"
  const usesPlanMaxUrls = form.max_urls_total === null

  const handleModeSelect = (mode: ScanMode) => {
    setScanMode(mode)
    if (mode === "QUICK") {
      setForm({
        ...DEFAULT_CRAWL_FORM,
        strategy: "HYBRID",
        max_urls_total: 50,
        max_depth: 1,
        concurrency: 5,
      })
    } else if (mode === "DEEP") {
      setForm({
        ...DEFAULT_CRAWL_FORM,
        strategy: "HYBRID",
        max_urls_total: null, // Plan limit
        max_depth: 3,
      })
    }
  }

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
    handleModeSelect("DEEP")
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
      setScanMode("CUSTOM")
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
    setScanMode("CUSTOM")
  }

  const handleCustomChange = (updater: (prev: CreateCrawlJobPayload) => CreateCrawlJobPayload) => {
    setForm(updater)
    setScanMode("CUSTOM")
  }

  return (
    <Card className="min-w-0">
      <CardHeader className="pb-4">
        <CardTitle className="text-base font-semibold">Start Scan</CardTitle>
      </CardHeader>
      <CardContent className="space-y-6">
        
        {/* Primary scan choices */}
        <div className="grid grid-cols-1 md:grid-cols-2 gap-4">
          <button
            type="button"
            onClick={() => handleModeSelect("QUICK")}
            className={`flex flex-col items-start text-left p-5 rounded-xl border-2 transition-all duration-[240ms] ease-[var(--e-out-quart)] ${
              scanMode === "QUICK" 
                ? "border-chrome bg-[rgb(var(--c-chrome)/0.06)]" 
                : "border-hair-2 hover:border-[rgb(var(--c-chrome)/0.3)] hover:bg-[var(--s-raised)]"
            }`}
          >
            <div className="flex items-center gap-3 mb-2">
              <div className={`p-2 rounded-lg ${scanMode === "QUICK" ? "bg-chrome text-[var(--chrome-ink)]" : "bg-[var(--s-raised)] text-ink-3"}`}>
                <Zap className="h-5 w-5" />
              </div>
              <h3 className="font-semibold text-base">Quick Scan</h3>
            </div>
            <p className="text-sm text-muted-foreground">
              Perfect for a quick overview. Analyzes the top 50 pages in seconds.
            </p>
          </button>

          <button
            type="button"
            onClick={() => handleModeSelect("DEEP")}
            className={`flex flex-col items-start text-left p-5 rounded-xl border-2 transition-all duration-[240ms] ease-[var(--e-out-quart)] ${
              scanMode === "DEEP" 
                ? "border-chrome bg-[rgb(var(--c-chrome)/0.06)]" 
                : "border-hair-2 hover:border-[rgb(var(--c-chrome)/0.3)] hover:bg-[var(--s-raised)]"
            }`}
          >
            <div className="flex items-center gap-3 mb-2">
              <div className={`p-2 rounded-lg ${scanMode === "DEEP" ? "bg-chrome text-[var(--chrome-ink)]" : "bg-[var(--s-raised)] text-ink-3"}`}>
                <Search className="h-5 w-5" />
              </div>
              <h3 className="font-semibold text-base">Deep Scan</h3>
            </div>
            <p className="text-sm text-muted-foreground">
              Comprehensive analysis of the entire site, including dynamic content. May take a few minutes.
            </p>
          </button>
        </div>

        {/* Primary action */}
        <div className="flex flex-col items-center gap-3 pt-2">
          <Button 
            size="lg" 
            className="w-full md:w-auto px-12 py-6 text-base font-semibold"
            onClick={handleSubmit} 
            disabled={isSubmitting || hasActiveJob}
          >
            {isSubmitting ? (
              <>
                <Loader2 className="h-5 w-5 animate-spin mr-2" />
                Starting...
              </>
            ) : (
              <>
                <Play className="h-5 w-5 mr-2 fill-current" />
                Start {scanMode === "QUICK" ? "Quick" : scanMode === "DEEP" ? "Deep" : "Custom"} Scan
              </>
            )}
          </Button>
          
          {hasActiveJob && (
            <p className="text-sm text-[var(--warn)] font-medium">
              {hasCancellingJob
                ? "Cancellation in progress. Please wait..."
                : "A scan is already running for this project."}
            </p>
          )}
        </div>

        {/* Advanced settings */}
        <div className="pt-4 border-t border-hair">
          <button
            type="button"
            onClick={() => setShowAdvanced(!showAdvanced)}
            className="flex items-center gap-2 text-sm font-medium text-muted-foreground hover:text-foreground transition-colors duration-[240ms] ease-[var(--e-out-quart)] mx-auto"
          >
            <Settings2 className="h-4 w-4" />
            Advanced Settings (Expert)
            {showAdvanced ? <ChevronUp className="h-4 w-4" /> : <ChevronDown className="h-4 w-4" />}
          </button>

          {showAdvanced && (
            <div className="mt-6 grid grid-cols-1 md:grid-cols-2 lg:grid-cols-4 gap-4 animate-in fade-in slide-in-from-top-2 duration-200">
              {/* Strategy */}
              <div className="space-y-2">
                <Label className="text-xs font-medium text-muted-foreground uppercase">Strategy</Label>
                <Select
                  value={form.strategy}
                  onValueChange={(v) =>
                    handleCustomChange((prev) => {
                      const strategy = v as CrawlStrategy
                      const sitemapOnly = strategy === "SITEMAP_ONLY"
                      return {
                        ...prev,
                        strategy,
                        sitemap_only: sitemapOnly,
                        discovery_mode: sitemapOnly ? "HYBRID" : prev.discovery_mode,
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
              </div>

              {!isSitemapOnlyStrategy && (
                <div className="space-y-2">
                  <Label className="text-xs font-medium text-muted-foreground uppercase">Discovery Mode</Label>
                  <Select
                    value={form.discovery_mode}
                    onValueChange={(v) =>
                      handleCustomChange((prev) => ({
                        ...prev,
                        discovery_mode: v as DiscoveryMode,
                      }))
                    }
                  >
                    <SelectTrigger>
                      <SelectValue />
                    </SelectTrigger>
                    <SelectContent>
                      <SelectItem value="HYBRID">Hybrid balanced</SelectItem>
                      <SelectItem value="REAL_CRAWL_FIRST">Real crawl first</SelectItem>
                    </SelectContent>
                  </Select>
                </div>
              )}

              {/* Max URLs */}
              <div className="space-y-2">
                <Label className="text-xs font-medium text-muted-foreground uppercase">Max URLs</Label>
                <div className="space-y-2">
                  <Select
                    value={usesPlanMaxUrls ? "all_site" : "custom"}
                    onValueChange={(value) =>
                      handleCustomChange((prev) => ({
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
                        handleCustomChange((prev) => ({
                          ...prev,
                          max_urls_total: e.target.value ? Number(e.target.value) : null,
                        }))
                      }
                    />
                  )}
                </div>
                {errors.max_urls_total && (
                  <p className="text-xs text-bad">{errors.max_urls_total}</p>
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
                      handleCustomChange((prev) => ({ ...prev, max_depth: Number(e.target.value) }))
                    }
                  />
                  {errors.max_depth && (
                    <p className="text-xs text-bad">{errors.max_depth}</p>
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
                    handleCustomChange((prev) => ({
                      ...prev,
                      concurrency: e.target.value ? Number(e.target.value) : null,
                    }))
                  }
                />
                {errors.concurrency && (
                  <p className="text-xs text-bad">{errors.concurrency}</p>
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
                      handleCustomChange((prev) => ({
                        ...prev,
                        crawl_discovery_budget_ratio: e.target.value ? Number(e.target.value) : null,
                      }))
                    }
                  />
                  {errors.crawl_discovery_budget_ratio && (
                    <p className="text-xs text-bad">{errors.crawl_discovery_budget_ratio}</p>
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
                    handleCustomChange((prev) => ({
                      ...prev,
                      params_policy: {
                        ...prev.params_policy,
                        pagination_max: Number(e.target.value),
                      },
                    }))
                  }
                />
                {errors.pagination_max && (
                  <p className="text-xs text-bad">{errors.pagination_max}</p>
                )}
              </div>

              {/* Switches */}
              <div className="space-y-3 lg:col-span-2">
                <Label className="text-xs font-medium text-muted-foreground uppercase">Options</Label>
                <div className="flex flex-wrap gap-x-6 gap-y-3">
                  <label className="flex items-center gap-2 text-sm">
                    <Switch
                      checked={form.allow_subdomains}
                      onCheckedChange={(v) => handleCustomChange((prev) => ({ ...prev, allow_subdomains: v }))}
                    />
                    <span>Subdomains</span>
                  </label>
                  <label className="flex items-center gap-2 text-sm">
                    <Switch
                      checked={form.respect_robots}
                      onCheckedChange={(v) => handleCustomChange((prev) => ({ ...prev, respect_robots: v }))}
                    />
                    <span>Robots.txt</span>
                  </label>
                </div>
              </div>

              {/* Params Allowlist Chips */}
              <div className="space-y-2 lg:col-span-4">
                <Label className="text-xs font-medium text-muted-foreground uppercase">URL Parameters (Allowlist)</Label>
                <div className="flex flex-wrap items-center gap-2">
                  {form.params_policy.allow_params.map((p) => (
                    <Badge key={p} variant="secondary" className="gap-1 text-xs">
                      {p}
                      <button
                        type="button"
                        onClick={() => removeChip(p)}
                        className="ml-0.5 transition-colors duration-[240ms] ease-[var(--e-out-quart)] hover:text-[var(--bad)]"
                      >
                        <X className="h-3 w-3" />
                        <span className="sr-only">Remove {p}</span>
                      </button>
                    </Badge>
                  ))}
                  <Input
                    className="h-7 w-28 min-w-0 text-xs"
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
              
              <div className="flex justify-end lg:col-span-4">
                <Button variant="ghost" size="sm" onClick={handleReset} disabled={isSubmitting}>
                  <RotateCcw className="h-3 w-3 mr-2" />
                  Reset to defaults
                </Button>
              </div>
            </div>
          )}
        </div>
      </CardContent>
    </Card>
  )
}
