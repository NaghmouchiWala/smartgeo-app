"use client"

import { useState, useEffect } from "react"
import { Card, CardContent, CardDescription, CardHeader, CardTitle } from "@/components/ui/card"
import { Badge } from "@/components/ui/badge"
import { Input } from "@/components/ui/input"
import { Button } from "@/components/ui/button"
import { fetchJSON } from "@/lib/api-client"
import { Skeleton } from "@/components/ui/skeleton"
import { Select, SelectContent, SelectItem, SelectTrigger, SelectValue } from "@/components/ui/select"
import { ArrowUpDown, Search } from "lucide-react"

interface Action {
  id: string
  page_id: string
  url: string
  type: string
  status: "PROPOSED" | "APPROVED" | "REJECTED" | "APPLIED"
  priority_score: number
  gsc_metrics?: {
    clicks?: number
    impressions?: number
    position?: number
  }
  updated_at: string
  created_at: string
  rationale?: string
  payload?: {
    current?: string
    proposed?: string
  }
}

interface ActionsResponse {
  items: Action[]
  total?: number
}

type SortField = "priority_score" | "updated_at"

export function DashboardActionsTab({ 
  projectId, 
  onActionClick,
  refreshTrigger = 0 
}: { 
  projectId: string
  onActionClick?: (action: Action) => void
  refreshTrigger?: number
}) {
  const [actions, setActions] = useState<Action[]>([])
  const [filteredActions, setFilteredActions] = useState<Action[]>([])
  const [status, setStatus] = useState<"PROPOSED" | "APPROVED" | "REJECTED" | "APPLIED">("PROPOSED")
  const [searchQuery, setSearchQuery] = useState("")
  const [sortField, setSortField] = useState<SortField>("priority_score")
  const [sortAsc, setSortAsc] = useState(false)
  const [loading, setLoading] = useState(true)
  const [error, setError] = useState<string | null>(null)

  // Load actions from API
  useEffect(() => {
    const loadActions = async () => {
      try {
        setLoading(true)
        const params: Record<string, string | number> = {
          status,
          limit: 100,
          offset: 0,
          project_id: projectId,
        }

        const res = await fetchJSON<ActionsResponse>("/actions/prioritized", params)

        if (res.error) throw new Error(res.error)
        setActions(res.data?.items || [])
      } catch (err) {
        setError(err instanceof Error ? err.message : "Failed to load actions")
      } finally {
        setLoading(false)
      }
    }

    loadActions()
  }, [status, projectId, refreshTrigger])

  // Filter and sort actions
  useEffect(() => {
    let filtered = actions

    // Search filter
    if (searchQuery) {
      filtered = filtered.filter(
        (a) => a.url.toLowerCase().includes(searchQuery.toLowerCase()) || a.type.toLowerCase().includes(searchQuery.toLowerCase())
      )
    }

    // Sort
    filtered.sort((a, b) => {
      const aVal = sortField === "priority_score" ? a.priority_score : new Date(a.updated_at).getTime()
      const bVal = sortField === "priority_score" ? b.priority_score : new Date(b.updated_at).getTime()

      return sortAsc ? aVal - bVal : bVal - aVal
    })

    setFilteredActions(filtered)
  }, [actions, searchQuery, sortField, sortAsc])

  if (error) {
    return (
      <div className="p-8 bg-destructive/10 border border-destructive/20 rounded-lg">
        <p className="text-destructive font-medium">Error: {error}</p>
      </div>
    )
  }

  return (
    <div className="space-y-6">
      {/* Filters */}
      <div className="grid grid-cols-1 md:grid-cols-3 gap-4">
        <Select value={status} onValueChange={(value) => setStatus(value as typeof status)}>
          <SelectTrigger>
            <SelectValue placeholder="Filter by status" />
          </SelectTrigger>
          <SelectContent>
            <SelectItem value="PROPOSED">Proposed</SelectItem>
            <SelectItem value="APPROVED">Approved</SelectItem>
            <SelectItem value="REJECTED">Rejected</SelectItem>
            <SelectItem value="APPLIED">Applied</SelectItem>
          </SelectContent>
        </Select>

        <div className="relative">
          <Search className="absolute left-3 top-2.5 h-4 w-4 text-muted-foreground" />
          <Input
            placeholder="Search by URL or type..."
            value={searchQuery}
            onChange={(e) => setSearchQuery(e.target.value)}
            className="pl-10"
          />
        </div>

        <div className="flex gap-2">
          <Select value={sortField} onValueChange={(value) => setSortField(value as SortField)}>
            <SelectTrigger>
              <SelectValue placeholder="Sort by" />
            </SelectTrigger>
            <SelectContent>
              <SelectItem value="priority_score">Priority Score</SelectItem>
              <SelectItem value="updated_at">Updated Date</SelectItem>
            </SelectContent>
          </Select>

          <Button variant="outline" size="sm" onClick={() => setSortAsc(!sortAsc)}>
            <ArrowUpDown className="h-4 w-4" />
          </Button>
        </div>
      </div>

      {/* Actions Table */}
      <Card>
        <CardHeader>
          <CardTitle>Action Queue</CardTitle>
          <CardDescription>
            {filteredActions.length} action{filteredActions.length !== 1 ? "s" : ""} found
          </CardDescription>
        </CardHeader>
        <CardContent>
          {loading ? (
            <div className="space-y-2">
              {[...Array(5)].map((_, i) => (
                <Skeleton key={i} className="h-12 w-full" />
              ))}
            </div>
          ) : (
            <div className="overflow-x-auto">
              <table className="w-full text-sm">
                <thead>
                  <tr className="border-b border-border text-muted-foreground text-xs font-medium uppercase">
                    <th className="text-left py-3 px-2">Priority</th>
                    <th className="text-left py-3 px-2">Type</th>
                    <th className="text-left py-3 px-2">URL</th>
                    <th className="text-center py-3 px-2">Clicks</th>
                    <th className="text-center py-3 px-2">Impressions</th>
                    <th className="text-center py-3 px-2">Pos.</th>
                    <th className="text-left py-3 px-2">Status</th>
                    <th className="text-left py-3 px-2">Updated</th>
                  </tr>
                </thead>
                <tbody>
                  {filteredActions.map((action) => (
                    <tr
                      key={action.id}
                      onClick={() => onActionClick?.(action)}
                      className="border-b border-border hover:bg-muted/50 cursor-pointer transition-colors"
                    >
                      <td className="py-3 px-2">
                        <div className="flex items-center gap-2">
                          <div className="w-2 h-8 bg-linear-to-r from-red-500 to-green-500 rounded-full" style={{
                            background: `linear-gradient(to right, #ef4444, #22c55e)`,
                            opacity: Math.min(action.priority_score / 100, 1)
                          }} />
                          <span className="font-semibold text-sm">{action.priority_score}</span>
                        </div>
                      </td>
                      <td className="py-3 px-2">
                        <Badge variant="outline" className="text-xs">
                          {action.type}
                        </Badge>
                      </td>
                      <td className="py-3 px-2 font-mono text-xs text-muted-foreground truncate max-w-xs">
                        {action.url}
                      </td>
                      <td className="py-3 px-2 text-center text-sm">{action.gsc_metrics?.clicks || "—"}</td>
                      <td className="py-3 px-2 text-center text-sm">{action.gsc_metrics?.impressions || "—"}</td>
                      <td className="py-3 px-2 text-center text-sm">{action.gsc_metrics?.position?.toFixed(1) || "—"}</td>
                      <td className="py-3 px-2">
                        <Badge variant={status === "PROPOSED" ? "secondary" : "default"}>{status}</Badge>
                      </td>
                      <td className="py-3 px-2 text-xs text-muted-foreground">{new Date(action.updated_at).toLocaleDateString()}</td>
                    </tr>
                  ))}
                  {!loading && filteredActions.length === 0 && (
                    <tr>
                      <td colSpan={8} className="py-8 text-center text-muted-foreground">
                        No actions found
                      </td>
                    </tr>
                  )}
                </tbody>
              </table>
            </div>
          )}
        </CardContent>
      </Card>
    </div>
  )
}
