import { Badge } from "@/components/ui/badge"
import { Card } from "@/components/ui/card"
import { Button } from "@/components/ui/button"
import {
  CheckCircle,
  AlertTriangle,
  Clock,
  Info,
  FileSearch,
  AlertCircle,
  BarChart3,
  X,
  Check,
  Loader2,
} from "lucide-react"

const kpis = [
  {
    label: "Pages scanned",
    value: "24,847",
    icon: FileSearch,
    change: null,
  },
  {
    label: "Issues found",
    value: "1,234",
    icon: AlertCircle,
    change: "-12% vs last audit",
  },
  {
    label: "Avg. health score",
    value: "76/100",
    icon: BarChart3,
    change: "+4 pts",
  },
]

const topIssues = [
  {
    type: "Missing meta description",
    severity: "High",
    affectedUrls: 456,
    priorityScore: 92,
  },
  {
    type: "Duplicate title tags",
    severity: "High",
    affectedUrls: 234,
    priorityScore: 87,
  },
  {
    type: "Broken internal links",
    severity: "Medium",
    affectedUrls: 89,
    priorityScore: 74,
  },
  {
    type: "Missing alt text",
    severity: "Low",
    affectedUrls: 312,
    priorityScore: 45,
  },
]

const validationQueue = [
  {
    id: "REC-001",
    action: "Add meta descriptions to 456 product pages",
    rule: "meta_description_missing",
    confidence: 95,
    status: "PROPOSED",
  },
  {
    id: "REC-002",
    action: "Deduplicate title tags on category pages",
    rule: "title_duplicate",
    confidence: 89,
    status: "APPROVED",
  },
  {
    id: "REC-003",
    action: "Fix 89 broken internal links",
    rule: "link_broken_internal",
    confidence: 98,
    status: "APPLIED",
  },
  {
    id: "REC-004",
    action: "Add alt text to 312 product images",
    rule: "img_alt_missing",
    confidence: 82,
    status: "REJECTED",
  },
]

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
}

const severityConfig = {
  High: "text-red-600 bg-red-50",
  Medium: "text-amber-600 bg-amber-50",
  Low: "text-muted-foreground bg-muted",
}

export function DashboardMockup() {
  return (
    <section id="features" className="py-20 px-4 sm:px-6 lg:px-8">
      <div className="max-w-7xl mx-auto">
        <div className="text-center mb-12">
          <h2 className="text-3xl sm:text-4xl font-bold text-foreground mb-4">
            A dashboard built for control
          </h2>
          <p className="text-lg text-muted-foreground max-w-2xl mx-auto">
            See everything at a glance. Review SEO + GEO insights (proxy-based), validate recommendations, and deploy with confidence.
          </p>
        </div>

        <Card className="p-0 overflow-hidden border border-border shadow-xl">
          {/* Window chrome */}
          <div className="bg-muted/50 px-6 py-4 border-b border-border flex items-center justify-between">
            <div className="flex items-center gap-4">
              <div className="flex items-center gap-2">
                <div className="w-3 h-3 rounded-full bg-red-400" />
                <div className="w-3 h-3 rounded-full bg-yellow-400" />
                <div className="w-3 h-3 rounded-full bg-green-400" />
              </div>
              <span className="text-sm font-medium text-foreground">1Click SEO Dashboard</span>
            </div>
            <div className="flex items-center gap-2">
              <Badge variant="secondary" className="text-xs">
                <Loader2 className="w-3 h-3 mr-1 animate-spin" />
                Syncing...
              </Badge>
              <Badge variant="secondary" className="text-xs">
                <Clock className="w-3 h-3 mr-1" />
                Last audit: 2h ago
              </Badge>
            </div>
          </div>

          <div className="p-6 space-y-8">
            {/* KPI Cards */}
            <div className="grid grid-cols-1 md:grid-cols-3 gap-4">
              {kpis.map((kpi) => (
                <div
                  key={kpi.label}
                  className="p-4 rounded-lg border border-border bg-card"
                >
                  <div className="flex items-start justify-between mb-2">
                    <span className="text-sm text-muted-foreground">{kpi.label}</span>
                    <kpi.icon className="w-4 h-4 text-muted-foreground" />
                  </div>
                  <div className="text-2xl font-bold text-foreground">{kpi.value}</div>
                  {kpi.change && (
                    <div className="text-xs text-accent mt-1">{kpi.change}</div>
                  )}
                </div>
              ))}
            </div>

            {/* Top Issues Table */}
            <div>
              <h3 className="text-sm font-semibold text-foreground mb-4">Top Issues</h3>
              <div className="overflow-x-auto">
                <table className="w-full text-sm">
                  <thead>
                    <tr className="border-b border-border">
                      <th className="text-left py-3 px-4 text-muted-foreground font-medium">Type</th>
                      <th className="text-left py-3 px-4 text-muted-foreground font-medium">Severity</th>
                      <th className="text-right py-3 px-4 text-muted-foreground font-medium">Affected URLs</th>
                      <th className="text-right py-3 px-4 text-muted-foreground font-medium">Priority Score</th>
                    </tr>
                  </thead>
                  <tbody>
                    {topIssues.map((issue) => (
                      <tr key={issue.type} className="border-b border-border last:border-0">
                        <td className="py-3 px-4 text-foreground">{issue.type}</td>
                        <td className="py-3 px-4">
                          <span className={`text-xs px-2 py-1 rounded-full ${severityConfig[issue.severity as keyof typeof severityConfig]}`}>
                            {issue.severity}
                          </span>
                        </td>
                        <td className="py-3 px-4 text-right text-muted-foreground">{issue.affectedUrls.toLocaleString()}</td>
                        <td className="py-3 px-4 text-right">
                          <span className="font-mono text-foreground">{issue.priorityScore}</span>
                        </td>
                      </tr>
                    ))}
                  </tbody>
                </table>
              </div>
            </div>

            {/* Validation Queue */}
            <div>
              <div className="flex items-center justify-between mb-4">
                <h3 className="text-sm font-semibold text-foreground">Validation Queue</h3>
                <div className="flex items-center gap-2 text-xs text-muted-foreground">
                  <span className="flex items-center gap-1">
                    <div className="w-2 h-2 rounded-full bg-blue-500" />
                    Proposed
                  </span>
                  <span className="flex items-center gap-1">
                    <div className="w-2 h-2 rounded-full bg-amber-500" />
                    Approved
                  </span>
                  <span className="flex items-center gap-1">
                    <div className="w-2 h-2 rounded-full bg-green-500" />
                    Applied
                  </span>
                  <span className="flex items-center gap-1">
                    <div className="w-2 h-2 rounded-full bg-red-500" />
                    Rejected
                  </span>
                </div>
              </div>
              <div className="space-y-3">
                {validationQueue.map((item) => {
                  const config = statusConfig[item.status as keyof typeof statusConfig]
                  const StatusIcon = config.icon
                  return (
                    <div
                      key={item.id}
                      className="flex items-center justify-between p-4 rounded-lg border border-border bg-card"
                    >
                      <div className="flex items-center gap-4">
                        <span className="text-xs font-mono text-muted-foreground">{item.id}</span>
                        <div>
                          <p className="text-sm text-foreground">{item.action}</p>
                          <p className="text-xs text-muted-foreground">
                            Rule: <code className="bg-muted px-1 rounded">{item.rule}</code>
                            <span className="mx-2">|</span>
                            Confidence: {item.confidence}%
                          </p>
                        </div>
                      </div>
                      <div className="flex items-center gap-3">
                        <span className={`flex items-center gap-1.5 text-xs px-2.5 py-1 rounded-full ${config.color}`}>
                          <StatusIcon className="w-3 h-3" />
                          {item.status}
                        </span>
                        {item.status === "PROPOSED" && (
                          <div className="flex items-center gap-2">
                            <Button variant="outline" size="sm" className="text-xs h-7 bg-transparent">
                              Reject
                            </Button>
                            <Button size="sm" className="text-xs h-7">
                              Approve
                            </Button>
                          </div>
                        )}
                      </div>
                    </div>
                  )
                })}
              </div>
            </div>
          </div>

          {/* Footer disclaimer */}
          <div className="px-6 py-3 bg-muted/30 border-t border-border flex items-center justify-center gap-2">
            <Info className="w-4 h-4 text-muted-foreground" />
            <span className="text-xs text-muted-foreground">
              Mock interface for demo purposes only
            </span>
          </div>
        </Card>
      </div>
    </section>
  )
}
