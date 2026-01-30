"use client"

import { useState, useEffect } from "react"
import { useRouter } from "next/navigation"
import { Button } from "@/components/ui/button"
import { Input } from "@/components/ui/input"
import { DashboardSidebar } from "@/components/dashboard-sidebar"
import { DashboardOverviewTab } from "@/components/dashboard-overview-tab"
import { DashboardActionsTab } from "@/components/dashboard-actions-tab"
import { DashboardAuditTab } from "@/components/dashboard-audit-tab"
import { DashboardInsightsTab } from "@/components/dashboard-insights-tab"
import { DashboardActionDrawer } from "@/components/dashboard-action-drawer"
import { Calendar } from "lucide-react"
import { Select, SelectContent, SelectItem, SelectTrigger, SelectValue } from "@/components/ui/select"
import { isAuthenticated, getProjectId, getUser, logout } from "@/lib/auth"

interface User {
  id: string
  name: string
  email: string
}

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

export default function DashboardPage() {
  const router = useRouter()
  const [user, setUser] = useState<User | null>(null)
  const [projectId, setProjectId] = useState<string | null>(null)
  const [isLoading, setIsLoading] = useState(true)
  const [activeTab, setActiveTab] = useState("overview")
  const [selectedAction, setSelectedAction] = useState<Action | null>(null)
  const [drawerOpen, setDrawerOpen] = useState(false)
  const [dateRange, setDateRange] = useState("7days")
  const [siteFilter, setSiteFilter] = useState("all")
  const demoUser = { name: "Demo User" } // Temporary declaration for demonstration purposes

  useEffect(() => {
    // Check if user is authenticated and has a project
    if (!isAuthenticated()) {
      router.push("/login")
      return
    }

    const currentProjectId = getProjectId()
    if (!currentProjectId) {
      router.push("/onboarding")
      return
    }

    const currentUser = getUser()
    setUser(currentUser)
    setProjectId(currentProjectId)
    setIsLoading(false)
  }, [router])

  const handleLogout = () => {
    logout()  // Clear all auth data (token, user, project_id)
    router.push("/login")
  }

  const handleActionClick = (action: Action) => {
    setSelectedAction(action)
    setDrawerOpen(true)
  }

  const handleChangeWebsite = () => {
    router.push("/onboarding")
  }

  if (isLoading) {
    return (
      <div className="min-h-screen bg-background flex items-center justify-center">
        <div className="text-center">
          <div className="animate-spin rounded-full h-12 w-12 border-b-2 border-primary mx-auto mb-4" />
          <p className="text-muted-foreground">Loading...</p>
        </div>
      </div>
    )
  }

  const tabLabels: Record<string, { label: string; description: string }> = {
    overview: { label: "Overview", description: "Dashboard overview and top actions" },
    actions: { label: "Actions", description: "Action queue and prioritization" },
    audit: { label: "Audit", description: "SEO audit summary and issues" },
    insights: { label: "Insights", description: "Search insights and opportunities" },
  }

  return (
    <div className="min-h-screen bg-background">
      {/* Sidebar */}
      <DashboardSidebar
        activeTab={activeTab}
        onTabChange={setActiveTab}
        userName={user?.name}
        onLogout={handleLogout}
      />

      {/* Main content */}
      <main className="ml-64">
        {/* Top bar */}
        <div className="fixed top-0 right-0 left-64 h-16 bg-background/80 backdrop-blur-md border-b border-border z-30 flex items-center justify-between px-6">
          <div>
            <h1 className="text-lg font-bold">{tabLabels[activeTab]?.label || activeTab}</h1>
            <p className="text-xs text-muted-foreground">{tabLabels[activeTab]?.description}</p>
          </div>

          {/* Filters */}
          <div className="flex items-center gap-3">
            <Select value={dateRange} onValueChange={setDateRange}>
              <SelectTrigger className="w-40">
                <Calendar className="w-4 h-4 mr-2" />
                <SelectValue placeholder="Date range" />
              </SelectTrigger>
              <SelectContent>
                <SelectItem value="7days">Last 7 days</SelectItem>
                <SelectItem value="30days">Last 30 days</SelectItem>
                <SelectItem value="90days">Last 90 days</SelectItem>
                <SelectItem value="alltime">All time</SelectItem>
              </SelectContent>
            </Select>

            <Select value={siteFilter} onValueChange={setSiteFilter}>
              <SelectTrigger className="w-40">
                <SelectValue placeholder="All sites" />
              </SelectTrigger>
              <SelectContent>
                <SelectItem value="all">All sites</SelectItem>
                <SelectItem value="site1">Site 1</SelectItem>
                <SelectItem value="site2">Site 2</SelectItem>
              </SelectContent>
            </Select>

            <Button variant="outline" size="sm">
              + Add Filter
            </Button>
          </div>
        </div>

        {/* Content area */}
        <div className="pt-20 px-6 pb-8">
          {activeTab === "overview" && projectId && (
            <DashboardOverviewTab projectId={projectId} onActionClick={handleActionClick} />
          )}

          {activeTab === "actions" && projectId && (
            <DashboardActionsTab projectId={projectId} onActionClick={handleActionClick} />
          )}

          {activeTab === "audit" && projectId && (
            <DashboardAuditTab projectId={projectId} />
          )}

          {activeTab === "insights" && projectId && (
            <DashboardInsightsTab projectId={projectId} />
          )}

          {!["overview", "actions", "audit", "insights"].includes(activeTab) && (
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
      />
    </div>
  )
}
