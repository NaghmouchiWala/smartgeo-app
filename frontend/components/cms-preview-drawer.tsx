"use client"

import { useCallback, useEffect, useState } from "react"
import { Sheet, SheetContent, SheetDescription, SheetHeader, SheetTitle } from "@/components/ui/sheet"
import { Alert, AlertDescription } from "@/components/ui/alert"
import { Badge } from "@/components/ui/badge"
import { Separator } from "@/components/ui/separator"
import { Skeleton } from "@/components/ui/skeleton"
import { AlertCircle, CheckCircle2, Clock3, XCircle } from "lucide-react"
import { useToast } from "@/hooks/use-toast"
import { getCmsPreview } from "@/lib/connections-api"
import type { CmsPreviewChange, CmsPreviewMetadata, CmsPreviewResponse } from "@/lib/connections-types"
import { CompanionBadge, VisibleContentBadge, WritePolicyBadge } from "./write-policy-badge"

interface CmsPreviewDrawerProps {
  projectId: string
  pageId: string
  isOpen: boolean
  onClose: () => void
}

export function CmsPreviewDrawer({ projectId, pageId, isOpen, onClose }: CmsPreviewDrawerProps) {
  const { toast } = useToast()
  const [loading, setLoading] = useState(true)
  const [preview, setPreview] = useState<CmsPreviewResponse | null>(null)

  const loadPreview = useCallback(async () => {
    setLoading(true)
    const response = await getCmsPreview(projectId, pageId)
    if (response.error || !response.data) {
      toast({
        title: "Failed to load preview",
        description: response.error || "Unknown error",
        variant: "destructive",
      })
      setPreview(null)
    } else {
      setPreview(response.data)
    }
    setLoading(false)
  }, [pageId, projectId, toast])

  useEffect(() => {
    if (isOpen && pageId) {
      void loadPreview()
    }
  }, [isOpen, pageId, loadPreview])

  const renderChangeValue = (value: string | null | undefined) => {
    if (!value) {
      return <span className="italic text-muted-foreground">Empty</span>
    }
    return <span className="break-words font-mono text-xs">{value}</span>
  }

  const metadata: CmsPreviewMetadata = preview?.metadata || {}
  const pageMeta = typeof metadata.page_id === "string" ? metadata.page_id : pageId
  const resourceType = typeof metadata.cms_resource_type === "string" ? metadata.cms_resource_type : "--"
  const resourceId = typeof metadata.cms_resource_id === "string" ? metadata.cms_resource_id : "--"
  const rawWarnings = Array.isArray(preview?.warnings) ? preview.warnings : Array.isArray(metadata.warnings) ? metadata.warnings : []
  const previewWarnings = rawWarnings.filter((item): item is string => typeof item === "string" && item.trim().length > 0)
  const connectionFreshness = [
    metadata.last_sync_at ? `Last CMS sync: ${new Date(metadata.last_sync_at).toLocaleString()}` : null,
    metadata.connection_updated_at ? `Connection updated: ${new Date(metadata.connection_updated_at).toLocaleString()}` : null,
  ].filter((item): item is string => Boolean(item))

  return (
    <Sheet open={isOpen} onOpenChange={onClose}>
      <SheetContent className="w-full overflow-y-auto sm:max-w-2xl">
        <SheetHeader>
          <SheetTitle>Content preview</SheetTitle>
          <SheetDescription>Preview how approved changes would affect this page before publishing</SheetDescription>
        </SheetHeader>

        {loading ? (
          <div className="mt-6 space-y-4">
            <Skeleton className="h-20 w-full" />
            <Skeleton className="h-40 w-full" />
            <Skeleton className="h-40 w-full" />
          </div>
        ) : !preview ? (
          <div className="mt-6">
            <Alert variant="destructive">
              <AlertDescription>Failed to load preview data.</AlertDescription>
            </Alert>
          </div>
        ) : (
          <div className="mt-6 space-y-6">
            <div className="space-y-3">
              <div>
                <div className="text-sm font-medium text-muted-foreground">Page reference</div>
                <div className="mt-1 font-mono text-xs break-all">{pageMeta}</div>
              </div>
              <div className="flex items-center gap-3">
                <div>
                  <div className="text-sm font-medium text-muted-foreground">CMS item type</div>
                  <Badge variant="secondary" className="mt-1">
                    {resourceType}
                  </Badge>
                </div>
                <div>
                  <div className="text-sm font-medium text-muted-foreground">CMS item ID</div>
                  <div className="mt-1 font-mono text-xs">{resourceId}</div>
                </div>
              </div>
              <div className="flex flex-wrap items-center gap-2">
                {metadata.seo_provider ? <Badge variant="outline">SEO provider: {metadata.seo_provider}</Badge> : null}
                {metadata.companion_version ? <Badge variant="outline">Companion {metadata.companion_version}</Badge> : null}
                {metadata.stale_sync ? (
                  <Badge variant="secondary" className="gap-1 border-amber-200 bg-amber-50 text-amber-700 dark:bg-amber-950/30 dark:text-amber-300">
                    <Clock3 className="h-3 w-3" />
                    Sync data may be stale
                  </Badge>
                ) : null}
                {metadata.stale_provider ? (
                  <Badge variant="secondary" className="gap-1 border-amber-200 bg-amber-50 text-amber-700 dark:bg-amber-950/30 dark:text-amber-300">
                    <Clock3 className="h-3 w-3" />
                    Provider state may be stale
                  </Badge>
                ) : null}
              </div>
              {connectionFreshness.length > 0 ? (
                <div className="rounded-md border border-border bg-muted/20 p-3 text-xs text-muted-foreground">
                  {connectionFreshness.map((line) => (
                    <div key={line}>{line}</div>
                  ))}
                </div>
              ) : null}
            </div>

            <Separator />

            <Alert variant={preview.safe_to_apply ? "default" : "destructive"}>
              {preview.safe_to_apply ? <CheckCircle2 className="h-4 w-4" /> : <AlertCircle className="h-4 w-4" />}
              <AlertDescription>
                {preview.safe_to_apply ? "These changes are safe to apply to the CMS resource." : "Review required: changes may need manual attention."}
              </AlertDescription>
            </Alert>

            {previewWarnings.length > 0 ? (
              <Alert variant="destructive">
                <AlertCircle className="h-4 w-4" />
                <AlertDescription>
                  <ul className="list-disc pl-4">
                    {previewWarnings.map((warning, index) => (
                      <li key={`${warning}-${index}`}>{warning}</li>
                    ))}
                  </ul>
                </AlertDescription>
              </Alert>
            ) : null}

            <div>
              <h3 className="mb-2 text-sm font-semibold">
                Changes Summary ({preview.total_changes} {preview.total_changes === 1 ? "change" : "changes"})
              </h3>
              {preview.total_changes === 0 ? (
                <div className="rounded-md border border-border bg-muted/20 p-4 text-sm text-muted-foreground">No changes detected for this page.</div>
              ) : (
                <div className="space-y-4">
                  {preview.changes.map((change: CmsPreviewChange, index: number) => (
                    <div key={`${change.action_id}:${change.field}:${index}`} className="space-y-3 rounded-lg border border-border p-4">
                      <div className="space-y-2">
                        <div className="text-sm font-medium">{change.field}</div>
                        <div className="flex flex-wrap items-center gap-2">
                          {change.mode ? (
                            <WritePolicyBadge mode={change.mode} />
                          ) : null}
                          {change.provider ? <Badge variant="outline">{change.provider}</Badge> : null}
                          {change.mode === "companion_enhanced" ? <CompanionBadge /> : null}
                          {change.applies_to_visible_content ? <VisibleContentBadge /> : null}
                        </div>
                        {change.write_target ? (
                          <p className="text-xs text-muted-foreground">
                            Target: <span className="font-mono">{change.write_target}</span>
                          </p>
                        ) : null}
                        {change.warning ? <p className="text-xs text-muted-foreground">{change.warning}</p> : null}
                      </div>

                      <div className="space-y-2">
                        <div>
                          <div className="mb-1 flex items-center gap-1.5 text-xs font-medium text-muted-foreground">
                            <XCircle className="h-3 w-3 text-red-600" />
                            Current Value
                          </div>
                          <div className="rounded-md border border-red-200 bg-red-50 p-3 dark:border-red-900/30 dark:bg-red-950/20">
                            {renderChangeValue(change.current)}
                          </div>
                        </div>

                        <div>
                          <div className="mb-1 flex items-center gap-1.5 text-xs font-medium text-muted-foreground">
                            <CheckCircle2 className="h-3 w-3 text-green-600" />
                            Proposed Value
                          </div>
                          <div className="rounded-md border border-green-200 bg-green-50 p-3 dark:border-green-900/30 dark:bg-green-950/20">
                            {renderChangeValue(change.proposed)}
                          </div>
                        </div>
                      </div>
                    </div>
                  ))}
                </div>
              )}
            </div>

            <Alert>
              <AlertDescription className="text-xs">This is a preview only. Nothing is published from this screen.</AlertDescription>
            </Alert>
          </div>
        )}
      </SheetContent>
    </Sheet>
  )
}

