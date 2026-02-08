"use client"

import Link from "next/link"
import { useRouter } from "next/navigation"
import { Button } from "@/components/ui/button"
import { Sheet, SheetContent } from "@/components/ui/sheet"
import { LogOut, BarChart3, Zap, TrendingUp, UserSquare as AlertSquare, FileText, Settings, Radar } from "lucide-react"

interface SidebarProps {
  activeTab: string
  onTabChange: (tab: string) => void
  userName?: string
  onLogout: () => void
  mobileOpen?: boolean
  onMobileClose?: () => void
}

const navItems = [
  { id: "overview", label: "Overview", icon: BarChart3 },
  { id: "actions", label: "Actions", icon: Zap },
  { id: "insights", label: "Insights", icon: TrendingUp },
  { id: "audit", label: "Audit", icon: AlertSquare },
  { id: "pages", label: "Pages", icon: FileText },
  { id: "crawl", label: "Crawl", icon: Radar },
  { id: "settings", label: "Settings", icon: Settings },
]

export function DashboardSidebar({ activeTab, onTabChange, userName, onLogout, mobileOpen, onMobileClose }: SidebarProps) {
  const sidebarContent = (
    <>
      {/* Logo */}
      <div className="p-6 border-b border-border">
        <Link href="/" className="flex items-center gap-2">
          <div className="w-10 h-10 bg-primary rounded-lg flex items-center justify-center">
            <span className="text-primary-foreground font-bold text-xl">1</span>
          </div>
          <span className="font-semibold text-foreground text-lg">Click SEO</span>
        </Link>
      </div>

      {/* Navigation */}
      <nav className="flex-1 px-4 py-6 space-y-2">
        {navItems.map((item) => {
          const Icon = item.icon
          const isActive = activeTab === item.id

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
              <Icon className="w-4 h-4" />
              <span>{item.label}</span>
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
      <Sheet open={mobileOpen} onOpenChange={onMobileClose}>
        <SheetContent side="left" className="w-64 p-0 flex flex-col">
          {sidebarContent}
        </SheetContent>
      </Sheet>
    </>
  )
}
