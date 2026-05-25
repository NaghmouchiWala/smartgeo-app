"use client"

import { useState, useEffect } from "react"
import { useRouter, useSearchParams } from "next/navigation"
import { Button } from "@/components/ui/button"
import { DashboardSidebar } from "@/components/dashboard-sidebar"
import { DashboardOverviewTab } from "@/components/dashboard-overview-tab"
import { DashboardActionsTab } from "@/components/dashboard-actions-tab"
import { DashboardAuditTab } from "@/components/dashboard-audit-tab"
import { DashboardInsightsTab } from "@/components/dashboard-insights-tab"
import { DashboardCrawlTab } from "@/components/dashboard-crawl-tab"
import { DashboardPagesTab } from "@/components/dashboard-pages-tab"
import { GeoOverviewTab } from "@/components/geo-overview-tab"
import { DashboardDeployTab } from "@/components/dashboard-deploy-tab"
import { DashboardConnectionsTab } from "@/components/dashboard-connections-tab"
import { DashboardActionDrawer } from "@/components/dashboard-action-drawer"
import { Menu } from "lucide-react"
import {
  clearProjectId,
  isAuthenticated,
  getProjectId,
  getUser,
  logout,
  setProjectId as setStoredProjectId,
  isEmailVerificationRequired,
} from "@/lib/auth"
import { fetchJSON } from "@/lib/api-client"
import type { DashboardAction } from "@/lib/action-types"
import { useToast } from "@/hooks/use-toast"
import { ProjectSwitcher } from "@/components/project-switcher"

interface User {
  id: string
  name: string
  email: string
  email_verified: boolean
}

interface Project {
  id: string
  name: string
  base_url: string
}

export function DashboardContent() {
  const router = useRouter()
  const searchParams = useSearchParams()
  const { toast } = useToast()
  const [user, setUser] = useState<User | null>(null)
  const [activeProjectId, setActiveProjectId] = useState<string | null>(null)
  const [projects, setProjects] = useState<Project[]>([])
  const [isLoading, setIsLoading] = useState(true)
  const initialTab = (() => {
    const tab = searchParams?.get("tab")
    const section = searchParams?.get("section")
    if (tab === "settings" && section === "connections") return "connections"
    return tab || "overview"
  })()
  const [activeTab, setActiveTab] = useState(initialTab)
  const [selectedAction, setSelectedAction] = useState<DashboardAction | null>(null)
  const [drawerOpen, setDrawerOpen] = useState(false)
  const [refreshTrigger, setRefreshTrigger] = useState(0)
  const [mobileMenuOpen, setMobileMenuOpen] = useState(false)
  const [isProcessingAction, setIsProcessingAction] = useState(false)
  const BATCH_ACTION_MAX = 500

  useEffect(() => {
    const tab = searchParams?.get("tab")
    const section = searchParams?.get("section")
    const nextTab = tab === "settings" && section === "connections" ? "connections" : tab || "overview"
    setActiveTab(nextTab)
  }, [searchParams])

  const chunkActionIds = (ids: string[], chunkSize: number): string[][] => {
    const chunks: string[][] = []
    for (let i = 0; i < ids.length; i += chunkSize) {
      chunks.push(ids.slice(i, i + chunkSize))
    }
    return chunks
  }

  useEffect(() => {
    const pid = getProjectId()
    const isAuth = isAuthenticated()
    const currentUser = getUser()

    if (!isAuth || !pid) {
      router.push("/login")
      return
    }

    if (isEmailVerificationRequired() && currentUser && currentUser.email_verified === false) {
      router.push("/verify-email")
      return
    }

    setUser(currentUser)
    setActiveProjectId(pid)
    setIsLoading(false)
  }, [router])

  useEffect(() => {
    const loadProjects = async () => {
      if (!activeProjectId) return

      const response = await fetchJSON<Project[]>("/projects")
      if (response.error) {
        toast({
          title: "Unable to load projects",
          description: response.error,
          variant: "destructive",
        })
        return
      }
      setProjects(response.data ?? [])
    }

    loadProjects()
  }, [activeProjectId, toast])

  if (isLoading) {
    return <div>Loading...</div>
  }

  if (!user || !activeProjectId) {
    return null
  }

  const handleLogout = () => {
    logout()
    router.push("/login")
  }

  const handleActionClick = (action: DashboardAction) => {
    setSelectedAction(action)
    setDrawerOpen(true)
  }

  const handleChangeWebsite = () => {
    clearProjectId()
    router.push("/onboarding?mode=switch")
  }

  const handleProjectSwitch = (projectId: string) => {
    if (projectId === activeProjectId) return

    setStoredProjectId(projectId)
    setActiveProjectId(projectId)
    setSelectedAction(null)
    setDrawerOpen(false)
    setRefreshTrigger((prev) => prev + 1)

    toast({
      title: "Website switched",
      description: "Dashboard data has been refreshed for the selected project.",
    })
  }

  const handleTabChange = (tab: string) => {
    setActiveTab(tab)
    // Update URL with new tab
    const params = new URLSearchParams(searchParams?.toString() || "")
    params.set("tab", tab)
    router.push(`/dashboard?${params.toString()}`, { scroll: false })
  }

  const handleApproveAction = async (actionId: string) => {
    setIsProcessingAction(true)
    try {
      const res = await fetchJSON(`/actions/${actionId}/approve`, {}, { method: "POST" })
      
      if (res.error) {
        toast({
          title: "Failed to approve action",
          description: res.error,
          variant: "destructive"
        })
        return
      }

      toast({
        title: "Action approved",
        description: "The action has been successfully approved."
      })

      // Close drawer and refresh actions list
      setDrawerOpen(false)
      setSelectedAction(null)
      setRefreshTrigger(prev => prev + 1)
    } catch (error) {
      toast({
        title: "Error",
        description: error instanceof Error ? error.message : "An unexpected error occurred",
        variant: "destructive"
      })
    } finally {
      setIsProcessingAction(false)
    }
  }

  const handleRejectAction = async (actionId: string) => {
    setIsProcessingAction(true)
    try {
      const res = await fetchJSON(`/actions/${actionId}/reject`, {}, { method: "POST" })
      
      if (res.error) {
        toast({
          title: "Failed to reject action",
          description: res.error,
          variant: "destructive"
        })
        return
      }

      toast({
        title: "Action rejected",
        description: "The action has been rejected."
      })

      // Close drawer and refresh actions list
      setDrawerOpen(false)
      setSelectedAction(null)
      setRefreshTrigger(prev => prev + 1)
    } catch (error) {
      toast({
        title: "Error",
        description: error instanceof Error ? error.message : "An unexpected error occurred",
        variant: "destructive"
      })
    } finally {
      setIsProcessingAction(false)
    }
  }

  const handleReopenAction = async (actionId: string) => {
    setIsProcessingAction(true)
    try {
      const res = await fetchJSON(`/actions/${actionId}/reopen`, {}, { method: "POST" })

      if (res.error) {
        toast({
          title: "Could not reopen recommendation",
          description: res.error,
          variant: "destructive",
        })
        return
      }

      toast({
        title: "Recommendation reopened",
        description: "It is back in review and can be accepted or rejected again.",
      })

      setDrawerOpen(false)
      setSelectedAction(null)
      setRefreshTrigger(prev => prev + 1)
    } catch (error) {
      toast({
        title: "Error",
        description: error instanceof Error ? error.message : "An unexpected error occurred",
        variant: "destructive",
      })
    } finally {
      setIsProcessingAction(false)
    }
  }

  const handleBatchApprove = async (actionIds: string[]) => {
    if (!activeProjectId || actionIds.length === 0) return
    setIsProcessingAction(true)
    try {
      let updated = 0
      let skipped = 0
      const chunks = chunkActionIds(actionIds, BATCH_ACTION_MAX)

      for (const chunk of chunks) {
        const res = await fetchJSON<{ updated: number; skipped: number }>("/actions/batch/approve", {}, {
          method: "POST",
          body: { project_id: activeProjectId, action_ids: chunk },
        })
        if (res.error) {
          throw new Error(res.error)
        }
        updated += res.data?.updated ?? 0
        skipped += res.data?.skipped ?? 0
      }

      toast({
        title: `${updated} action${updated !== 1 ? "s" : ""} approved`,
        description: `${skipped} skipped (already processed).`,
      })
      setRefreshTrigger(prev => prev + 1)
    } catch (error) {
      toast({
        title: "Batch approve failed",
        description: error instanceof Error ? error.message : "An unexpected error occurred",
        variant: "destructive",
      })
    } finally {
      setIsProcessingAction(false)
    }
  }

  const handleBatchReject = async (actionIds: string[]) => {
    if (!activeProjectId || actionIds.length === 0) return
    setIsProcessingAction(true)
    try {
      let updated = 0
      let skipped = 0
      const chunks = chunkActionIds(actionIds, BATCH_ACTION_MAX)

      for (const chunk of chunks) {
        const res = await fetchJSON<{ updated: number; skipped: number }>("/actions/batch/reject", {}, {
          method: "POST",
          body: { project_id: activeProjectId, action_ids: chunk },
        })
        if (res.error) {
          throw new Error(res.error)
        }
        updated += res.data?.updated ?? 0
        skipped += res.data?.skipped ?? 0
      }

      toast({
        title: `${updated} action${updated !== 1 ? "s" : ""} rejected`,
        description: `${skipped} skipped (already processed).`,
      })
      setRefreshTrigger(prev => prev + 1)
    } catch (error) {
      toast({
        title: "Batch reject failed",
        description: error instanceof Error ? error.message : "An unexpected error occurred",
        variant: "destructive",
      })
    } finally {
      setIsProcessingAction(false)
    }
  }

  const tabLabels: Record<string, { label: string; description: string }> = {
    overview: { label: "Summary", description: "Health snapshot and top opportunities" },
    actions: { label: "Recommendations", description: "Review recommendations, then publish only eligible changes" },
    audit: { label: "Site Issues", description: "What to fix first, by impact" },
    insights: { label: "Performance", description: "Traffic and visibility trends" },
    geo: { label: "AI Visibility", description: "Visibility signals for AI-powered search" },
    pages: { label: "Pages", description: "Page-level performance and health" },
    crawl: { label: "Site Scan", description: "Scan jobs and discovered pages" },
    connections: { label: "Connections", description: "Connect Google Search Console and CMS integrations" },
    deploy: { label: "Publish", description: "Push approved improvements to your store" },
  }

  return (
    <div className="flex h-screen w-full bg-background overflow-hidden">
      {/* Sidebar */}
      <DashboardSidebar
        activeTab={activeTab}
        onTabChange={handleTabChange}
        userName={user?.name}
        projectId={activeProjectId}
        onLogout={handleLogout}
        mobileOpen={mobileMenuOpen}
        onMobileClose={() => setMobileMenuOpen(false)}
        refreshTrigger={refreshTrigger}
      />

      {/* Main content */}
      <main className="flex-1 min-w-0 lg:ml-64 overflow-y-auto">
        {/* Top bar */}
        <div className="fixed top-0 right-0 left-0 z-30 flex min-h-24 flex-col items-stretch justify-center gap-2 border-b border-border bg-background/90 px-4 py-3 backdrop-blur-md sm:h-16 sm:min-h-16 sm:flex-row sm:items-center sm:justify-between sm:px-6 lg:left-64">
          <div className="flex min-w-0 items-center gap-3">
            {/* Mobile hamburger */}
            <Button
              variant="ghost"
              size="sm"
              className="lg:hidden"
              onClick={() => setMobileMenuOpen(true)}
            >
              <Menu className="h-5 w-5" />
            </Button>
            
            <div className="min-w-0">
              <h1 className="truncate text-lg font-bold">{tabLabels[activeTab]?.label || activeTab}</h1>
              <p className="line-clamp-1 text-xs text-muted-foreground">{tabLabels[activeTab]?.description}</p>
            </div>
          </div>

          {/* Right side buttons */}
          <div className="min-w-0 sm:flex sm:items-center sm:gap-3">
            <ProjectSwitcher
              projects={projects}
              value={activeProjectId}
              onChange={handleProjectSwitch}
              onAddWebsite={handleChangeWebsite}
              className="w-full sm:w-auto"
            />
          </div>
        </div>

        {/* Tab content */}
        <div className="mt-28 w-full pb-8 sm:mt-16">
          {activeTab === "overview" && activeProjectId && (
            <DashboardOverviewTab 
              projectId={activeProjectId} 
              onActionClick={handleActionClick}
              refreshTrigger={refreshTrigger}
            />
          )}

          {activeTab === "actions" && activeProjectId && (
            <DashboardActionsTab 
              projectId={activeProjectId} 
              onActionClick={handleActionClick}
              refreshTrigger={refreshTrigger}
              onBatchApprove={handleBatchApprove}
              onBatchReject={handleBatchReject}
              isProcessing={isProcessingAction}
            />
          )}

          {activeTab === "audit" && activeProjectId && (
            <DashboardAuditTab projectId={activeProjectId} />
          )}

          {activeTab === "insights" && activeProjectId && (
            <DashboardInsightsTab projectId={activeProjectId} />
          )}

          {activeTab === "geo" && activeProjectId && <GeoOverviewTab projectId={activeProjectId} />}

          {activeTab === "crawl" && activeProjectId && (
            <DashboardCrawlTab
              projectId={activeProjectId}
              onDataChanged={() => setRefreshTrigger((prev) => prev + 1)}
            />
          )}

          {activeTab === "pages" && activeProjectId && (
            <DashboardPagesTab projectId={activeProjectId} onNavigateToCrawl={() => handleTabChange("crawl")} refreshTrigger={refreshTrigger} />
          )}

          {activeTab === "connections" && activeProjectId && (
            <DashboardConnectionsTab projectId={activeProjectId} />
          )}

          {activeTab === "deploy" && activeProjectId && (
            <DashboardDeployTab
              projectId={activeProjectId}
              refreshTrigger={refreshTrigger}
              onOpenRecommendations={() => handleTabChange("actions")}
            />
          )}

          {!["overview", "actions", "audit", "insights", "geo", "crawl", "pages", "connections", "deploy"].includes(activeTab) && (
            <div className="p-12 text-center">
              <p className="text-muted-foreground">
                {activeTab.charAt(0).toUpperCase() + activeTab.slice(1)} section coming soon
              </p>
            </div>
          )}
        </div>
      </main>

      {/* Action Detail Drawer */}
      <DashboardActionDrawer
        action={selectedAction}
        isOpen={drawerOpen}
        onClose={() => setDrawerOpen(false)}
        onApprove={handleApproveAction}
        onReject={handleRejectAction}
        onReopen={handleReopenAction}
        isProcessing={isProcessingAction}
      />
    </div>
  )
}

