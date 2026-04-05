import { Badge } from "@/components/ui/badge"
import { Card } from "@/components/ui/card"
import { Button } from "@/components/ui/button"
import { CheckCircle, Clock, Info, FileSearch, AlertCircle, BarChart3, X, Check, Loader2 } from "lucide-react"
import { getMarketingCopy } from "@/lib/marketing-copy"
import type { MarketingLocale } from "@/lib/marketing-locale"

const kpiIcons = [FileSearch, AlertCircle, BarChart3]
const issueSeverities = ["high", "high", "medium", "low"] as const

const statusConfig = {
  PROPOSED: {
    color: "bg-blue-100 text-blue-700",
    icon: Clock,
  },
  APPROVED: {
    color: "bg-amber-100 text-amber-700",
    icon: Check,
  },
  APPLIED: {
    color: "bg-green-100 text-green-700",
    icon: CheckCircle,
  },
  REJECTED: {
    color: "bg-red-100 text-red-700",
    icon: X,
  },
} as const

const severityConfig = {
  high: "text-red-600 bg-red-50",
  medium: "text-amber-600 bg-amber-50",
  low: "text-muted-foreground bg-muted",
} as const

type DashboardMockupProps = {
  locale: MarketingLocale
}

export function DashboardMockup({ locale }: DashboardMockupProps) {
  const copy = getMarketingCopy(locale)

  const kpis = [
    { label: copy.dashboard.kpis.pagesScanned, value: "24,847", icon: kpiIcons[0], change: null },
    { label: copy.dashboard.kpis.issuesFound, value: "1,234", icon: kpiIcons[1], change: copy.dashboard.kpis.issuesChange },
    { label: copy.dashboard.kpis.avgHealthScore, value: "76/100", icon: kpiIcons[2], change: copy.dashboard.kpis.scoreChange },
  ]

  const topIssues = [
    { type: copy.dashboard.issues[0], severity: copy.dashboard.severities.high, affectedUrls: 456, priorityScore: 92, key: issueSeverities[0] },
    { type: copy.dashboard.issues[1], severity: copy.dashboard.severities.high, affectedUrls: 234, priorityScore: 87, key: issueSeverities[1] },
    { type: copy.dashboard.issues[2], severity: copy.dashboard.severities.medium, affectedUrls: 89, priorityScore: 74, key: issueSeverities[2] },
    { type: copy.dashboard.issues[3], severity: copy.dashboard.severities.low, affectedUrls: 312, priorityScore: 45, key: issueSeverities[3] },
  ]

  const validationQueue = [
    { id: "REC-001", action: copy.dashboard.queueActions.metaDescriptions, rule: "meta_description_missing", confidence: 95, status: "PROPOSED" as const },
    { id: "REC-002", action: copy.dashboard.queueActions.deduplicateTitles, rule: "title_duplicate", confidence: 89, status: "APPROVED" as const },
    { id: "REC-003", action: copy.dashboard.queueActions.brokenLinks, rule: "link_broken_internal", confidence: 98, status: "APPLIED" as const },
    { id: "REC-004", action: copy.dashboard.queueActions.addAltText, rule: "img_alt_missing", confidence: 82, status: "REJECTED" as const },
  ]

  return (
    <section id="features" className="py-20 px-4 sm:px-6 lg:px-8">
      <div className="max-w-7xl mx-auto">
        <div className="text-center mb-12">
          <h2 className="text-3xl sm:text-4xl font-bold text-foreground mb-4">{copy.dashboard.heading}</h2>
          <p className="text-lg text-muted-foreground max-w-2xl mx-auto">{copy.dashboard.subheading}</p>
        </div>

        <Card className="p-0 overflow-hidden border border-border shadow-xl">
          <div className="bg-muted/50 px-6 py-4 border-b border-border flex items-center justify-between">
            <div className="flex items-center gap-4">
              <div className="flex items-center gap-2">
                <div className="w-3 h-3 rounded-full bg-red-400" />
                <div className="w-3 h-3 rounded-full bg-yellow-400" />
                <div className="w-3 h-3 rounded-full bg-green-400" />
              </div>
              <span className="text-sm font-medium text-foreground">{copy.dashboard.windowTitle}</span>
            </div>
            <div className="flex items-center gap-2">
              <Badge variant="secondary" className="text-xs">
                <Loader2 className="w-3 h-3 mr-1 animate-spin" />
                {copy.dashboard.syncing}
              </Badge>
              <Badge variant="secondary" className="text-xs">
                <Clock className="w-3 h-3 mr-1" />
                {copy.dashboard.lastAudit}
              </Badge>
            </div>
          </div>

          <div className="p-6 space-y-8">
            <div className="grid grid-cols-1 md:grid-cols-3 gap-4">
              {kpis.map((kpi) => (
                <div key={kpi.label} className="p-4 rounded-lg border border-border bg-card">
                  <div className="flex items-start justify-between mb-2">
                    <span className="text-sm text-muted-foreground">{kpi.label}</span>
                    <kpi.icon className="w-4 h-4 text-muted-foreground" />
                  </div>
                  <div className="text-2xl font-bold text-foreground">{kpi.value}</div>
                  {kpi.change && <div className="text-xs text-accent mt-1">{kpi.change}</div>}
                </div>
              ))}
            </div>

            <div>
              <h3 className="text-sm font-semibold text-foreground mb-4">{copy.dashboard.topIssues}</h3>
              <div className="overflow-x-auto">
                <table className="w-full text-sm">
                  <thead>
                    <tr className="border-b border-border">
                      <th className="text-left py-3 px-4 text-muted-foreground font-medium">{copy.dashboard.table.type}</th>
                      <th className="text-left py-3 px-4 text-muted-foreground font-medium">{copy.dashboard.table.severity}</th>
                      <th className="text-right py-3 px-4 text-muted-foreground font-medium">{copy.dashboard.table.affectedUrls}</th>
                      <th className="text-right py-3 px-4 text-muted-foreground font-medium">{copy.dashboard.table.priorityScore}</th>
                    </tr>
                  </thead>
                  <tbody>
                    {topIssues.map((issue) => (
                      <tr key={issue.type} className="border-b border-border last:border-0">
                        <td className="py-3 px-4 text-foreground">{issue.type}</td>
                        <td className="py-3 px-4">
                          <span className={`text-xs px-2 py-1 rounded-full ${severityConfig[issue.key]}`}>{issue.severity}</span>
                        </td>
                        <td className="py-3 px-4 text-right text-muted-foreground">{issue.affectedUrls.toLocaleString()}</td>
                        <td className="py-3 px-4 text-right"><span className="font-mono text-foreground">{issue.priorityScore}</span></td>
                      </tr>
                    ))}
                  </tbody>
                </table>
              </div>
            </div>

            <div>
              <div className="flex items-center justify-between mb-4">
                <h3 className="text-sm font-semibold text-foreground">{copy.dashboard.validationQueue}</h3>
                <div className="flex items-center gap-2 text-xs text-muted-foreground">
                  <span className="flex items-center gap-1"><div className="w-2 h-2 rounded-full bg-blue-500" />{copy.dashboard.legends.proposed}</span>
                  <span className="flex items-center gap-1"><div className="w-2 h-2 rounded-full bg-amber-500" />{copy.dashboard.legends.approved}</span>
                  <span className="flex items-center gap-1"><div className="w-2 h-2 rounded-full bg-green-500" />{copy.dashboard.legends.applied}</span>
                  <span className="flex items-center gap-1"><div className="w-2 h-2 rounded-full bg-red-500" />{copy.dashboard.legends.rejected}</span>
                </div>
              </div>
              <div className="space-y-3">
                {validationQueue.map((item) => {
                  const config = statusConfig[item.status]
                  const StatusIcon = config.icon
                  return (
                    <div key={item.id} className="flex items-center justify-between p-4 rounded-lg border border-border bg-card">
                      <div className="flex items-center gap-4">
                        <span className="text-xs font-mono text-muted-foreground">{item.id}</span>
                        <div>
                          <p className="text-sm text-foreground">{item.action}</p>
                          <p className="text-xs text-muted-foreground">
                            {copy.dashboard.ruleLabel}: <code className="bg-muted px-1 rounded">{item.rule}</code>
                            <span className="mx-2">|</span>
                            {copy.dashboard.confidenceLabel}: {item.confidence}%
                          </p>
                        </div>
                      </div>
                      <div className="flex items-center gap-3">
                        <span className={`flex items-center gap-1.5 text-xs px-2.5 py-1 rounded-full ${config.color}`}>
                          <StatusIcon className="w-3 h-3" />
                          {copy.dashboard.legends[item.status.toLowerCase() as keyof typeof copy.dashboard.legends]}
                        </span>
                        {item.status === "PROPOSED" && (
                          <div className="flex items-center gap-2">
                            <Button variant="outline" size="sm" className="text-xs h-7 bg-transparent">{copy.dashboard.queueActions.reject}</Button>
                            <Button size="sm" className="text-xs h-7">{copy.dashboard.queueActions.approve}</Button>
                          </div>
                        )}
                      </div>
                    </div>
                  )
                })}
              </div>
            </div>
          </div>

          <div className="px-6 py-3 bg-muted/30 border-t border-border flex items-center justify-center gap-2">
            <Info className="w-4 h-4 text-muted-foreground" />
            <span className="text-xs text-muted-foreground">{copy.dashboard.mockDisclaimer}</span>
          </div>
        </Card>
      </div>
    </section>
  )
}
