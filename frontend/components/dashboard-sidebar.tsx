"use client"

import { useEffect, useState } from "react"
import Link from "next/link"
import { Button } from "@/components/ui/button"
import { Sheet, SheetContent, SheetDescription, SheetHeader, SheetTitle } from "@/components/ui/sheet"
import {
  LogOut,
  BarChart3,
  Zap,
  TrendingUp,
  UserSquare as AlertSquare,
  FileText,
  Rocket,
  Radar,
  Target,
  Link2,
} from "lucide-react"
import { fetchJSON } from "@/lib/api-client"
import { BrandLogo } from "@/components/brand-logo"

interface SidebarProps {
  activeTab: string
  onTabChange: (tab: string) => void
  userName?: string
  projectId?: string
  onLogout: () => void
  mobileOpen?: boolean
  onMobileClose?: () => void
  refreshTrigger?: number
}

interface CountsResponse {
  pending_actions: number
  total_pages: number
}

const navItems = [
  { id: "overview", label: "Summary", icon: BarChart3 },
  { id: "actions", label: "Recommendations", icon: Zap, countKey: "pending" as const },
  { id: "insights", label: "Performance", icon: TrendingUp },
  { id: "geo", label: "AI Visibility", icon: Target },
  { id: "audit", label: "Site Issues", icon: AlertSquare },
  { id: "pages", label: "Pages", icon: FileText, countKey: "pages" as const },
  { id: "crawl", label: "Site Scan", icon: Radar },
  { id: "connections", label: "Connections", icon: Link2 },
  { id: "deploy", label: "Publish", icon: Rocket },
]

export function DashboardSidebar({
  activeTab,
  onTabChange,
  userName,
  projectId,
  onLogout,
  mobileOpen,
  onMobileClose,
  refreshTrigger = 0,
}: SidebarProps) {
  const [counts, setCounts] = useState<{ pending: number; pages: number }>({ pending: 0, pages: 0 })

  useEffect(() => {
    const loadCounts = async () => {
      if (!projectId) return

      try {
        const countsRes = await fetchJSON<CountsResponse>(`/projects/${projectId}/stats/counts`)
        if (countsRes.error || !countsRes.data) {
          throw new Error(countsRes.error || "Counts unavailable")
        }
        setCounts({
          pending: countsRes.data.pending_actions ?? 0,
          pages: countsRes.data.total_pages ?? 0,
        })
      } catch {
        setCounts({ pending: 0, pages: 0 })
      }
    }

    void loadCounts()
  }, [projectId, refreshTrigger])

  const sidebarContent = (
    <>
      {/* Logo */}
      <div className="p-6 border-b border-border">
        <Link href="/" className="flex items-center justify-center pl-3">
          <BrandLogo iconClassName="h-12 w-[180px]" />
        </Link>
      </div>

      {/* Navigation */}
      <nav className="flex-1 px-4 py-6 space-y-2">
        {navItems.map((item) => {
          const Icon = item.icon
          const isActive = activeTab === item.id
          const count = item.countKey ? counts[item.countKey] : null

          return (
            <button
              key={item.id}
              onClick={() => {
                onTabChange(item.id)
                onMobileClose?.()
              }}
              className={`w-full flex items-center gap-3 px-4 py-3 rounded-lg transition-colors text-sm font-medium ${
                isActive
                  ? "bg-primary text-primary-foreground"
                  : "text-foreground/70 hover:text-foreground hover:bg-muted"
              }`}
            >
              <span className="flex items-center gap-3">
                <Icon className="w-4 h-4" />
                <span>{item.label}</span>
              </span>
              {count !== null && count > 0 && (
                <span
                  className={`ml-auto text-[10px] font-bold rounded-full px-1.5 py-0.5 min-w-5 text-center ${
                    isActive ? "bg-primary-foreground/20 text-primary-foreground" : "bg-primary/10 text-primary"
                  }`}
                >
                  {count > 99 ? "99+" : count}
                </span>
              )}
            </button>
          )
        })}
      </nav>

      {/* User & Logout */}
      <div className="p-6 border-t border-border space-y-4">
        {userName && (
          <div className="text-xs text-muted-foreground">
            <p className="font-medium text-foreground">{userName}</p>
          </div>
        )}
        <Button onClick={onLogout} variant="outline" size="sm" className="w-full gap-2 bg-transparent">
          <LogOut className="w-4 h-4" />
          Logout
        </Button>
      </div>
    </>
  )

  return (
    <>
      {/* Desktop Sidebar */}
      <aside className="hidden lg:flex fixed left-0 top-0 h-screen w-64 bg-card border-r border-border flex-col">
        {sidebarContent}
      </aside>

      {/* Mobile Sheet */}
      <Sheet
        open={mobileOpen}
        onOpenChange={(open) => {
          if (!open) onMobileClose?.()
        }}
      >
        <SheetContent side="left" className="w-64 p-0 flex flex-col">
          <SheetHeader className="sr-only">
            <SheetTitle>Dashboard Navigation</SheetTitle>
            <SheetDescription>Navigate between dashboard sections</SheetDescription>
          </SheetHeader>
          {sidebarContent}
        </SheetContent>
      </Sheet>
    </>
  )
}
