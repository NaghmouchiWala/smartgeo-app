"use client"

import { useCallback, useEffect, useState } from "react"
import { Card, CardContent, CardDescription, CardHeader, CardTitle } from "@/components/ui/card"
import { Button } from "@/components/ui/button"
import { Badge } from "@/components/ui/badge"
import { Table, TableBody, TableCell, TableHead, TableHeader, TableRow } from "@/components/ui/table"
import { Skeleton } from "@/components/ui/skeleton"
import { ChevronLeft, ChevronRight, Eye } from "lucide-react"
import { useToast } from "@/hooks/use-toast"
import { getCmsMappings } from "@/lib/connections-api"
import type { CmsMapping } from "@/lib/connections-types"
import { CmsPreviewDrawer } from "@/components/cms-preview-drawer"

interface CmsMappingsTableProps {
  projectId: string
  refreshKey?: number
}

export function CmsMappingsTable({ projectId, refreshKey = 0 }: CmsMappingsTableProps) {
  const { toast } = useToast()
  const [loading, setLoading] = useState(true)
  const [mappings, setMappings] = useState<CmsMapping[]>([])
  const [total, setTotal] = useState(0)
  const [limit] = useState(20)
  const [offset, setOffset] = useState(0)
  const [selectedPageId, setSelectedPageId] = useState<string | null>(null)
  const [previewOpen, setPreviewOpen] = useState(false)

  const loadMappings = useCallback(async () => {
    setLoading(true)
    const response = await getCmsMappings(projectId, limit, offset)
    if (response.error || !response.data) {
      toast({
        title: "Failed to load mappings",
        description: response.error || "Unknown error",
        variant: "destructive",
      })
      setMappings([])
      setTotal(0)
    } else {
      setMappings(response.data.items || [])
      setTotal(response.data.total ?? (response.data.items?.length || 0))
    }
    setLoading(false)
  }, [limit, offset, projectId, toast])

  useEffect(() => {
    void loadMappings()
  }, [loadMappings, refreshKey])

  const handlePreview = (pageId: string) => {
    setSelectedPageId(pageId)
    setPreviewOpen(true)
  }

  const getSyncStatusBadge = (status: string) => {
    switch (status) {
      case "SYNCED":
        return (
          <Badge variant="outline" className="tone-ok">
            Synced
          </Badge>
        )
      case "STALE":
        return (
          <Badge variant="outline" className="tone-warn">
            Stale
          </Badge>
        )
      case "ERROR":
        return (
          <Badge variant="outline" className="tone-bad">
            Error
          </Badge>
        )
      default:
        return <Badge variant="outline" className="tone-neutral">{status}</Badge>
    }
  }

  const currentPage = Math.floor(offset / limit) + 1
  const totalPages = Math.max(1, Math.ceil(total / limit))
  const hasNext = offset + limit < total
  const hasPrev = offset > 0

  return (
    <>
      <Card className="dash-card">
        <CardHeader>
          <CardTitle className="text-lg">Page Mappings</CardTitle>
          <CardDescription>Pages mapped to WordPress resources ({total} total)</CardDescription>
        </CardHeader>
        <CardContent>
          {loading ? (
            <div className="space-y-2">
              {[...Array(5)].map((_, i) => (
                <Skeleton key={i} className="h-12 w-full" />
              ))}
            </div>
          ) : mappings.length === 0 ? (
            <div className="rounded-[var(--r-2)] border border-hair bg-[var(--s-sunken)] p-8 text-center text-sm text-muted-foreground">
              No page mappings found. Sync CMS pages to create mappings.
            </div>
          ) : (
            <>
              <div className="rounded-[var(--r-2)] border border-hair bg-[var(--s-sunken)] px-3">
                <Table className="data-table">
                  <TableHeader>
                    <TableRow>
                      <TableHead>Page URL</TableHead>
                      <TableHead>Resource Type</TableHead>
                      <TableHead>Resource ID</TableHead>
                      <TableHead>Status</TableHead>
                      <TableHead>Updated</TableHead>
                      <TableHead className="text-right">Actions</TableHead>
                    </TableRow>
                  </TableHeader>
                  <TableBody>
                    {mappings.map((mapping) => (
                      <TableRow key={`${mapping.page_id}:${mapping.cms_resource_id}`}>
                        <TableCell className="max-w-xs truncate font-data text-xs" title={mapping.url}>
                          {mapping.url}
                        </TableCell>
                        <TableCell>
                          <Badge variant="secondary">{mapping.cms_resource_type}</Badge>
                        </TableCell>
                        <TableCell className="font-data text-xs text-ink-3">{mapping.cms_resource_id}</TableCell>
                        <TableCell>{getSyncStatusBadge(mapping.sync_status)}</TableCell>
                        <TableCell className="text-xs text-muted-foreground">
                          {mapping.updated_at ? new Date(mapping.updated_at).toLocaleDateString() : "—"}
                        </TableCell>
                        <TableCell className="text-right">
                          <Button onClick={() => handlePreview(mapping.page_id)} size="sm" variant="ghost" className="gap-1.5">
                            <Eye className="h-3.5 w-3.5" />
                            Preview
                          </Button>
                        </TableCell>
                      </TableRow>
                    ))}
                  </TableBody>
                </Table>
              </div>

              {totalPages > 1 && (
                <div className="mt-4 flex items-center justify-between">
                  <div className="text-sm text-muted-foreground">
                    Page {currentPage} of {totalPages}
                  </div>
                  <div className="flex gap-2">
                    <Button onClick={() => setOffset((prev) => prev - limit)} disabled={!hasPrev} size="sm" variant="outline" className="gap-1">
                      <ChevronLeft className="h-4 w-4" />
                      Previous
                    </Button>
                    <Button onClick={() => setOffset((prev) => prev + limit)} disabled={!hasNext} size="sm" variant="outline" className="gap-1">
                      Next
                      <ChevronRight className="h-4 w-4" />
                    </Button>
                  </div>
                </div>
              )}
            </>
          )}
        </CardContent>
      </Card>

      {selectedPageId && (
        <CmsPreviewDrawer
          projectId={projectId}
          pageId={selectedPageId}
          isOpen={previewOpen}
          onClose={() => {
            setPreviewOpen(false)
            setSelectedPageId(null)
          }}
        />
      )}
    </>
  )
}
