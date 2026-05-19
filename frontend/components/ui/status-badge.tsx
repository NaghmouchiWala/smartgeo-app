import { Badge } from "@/components/ui/badge"

interface StatusBadgeProps {
  status: string
  className?: string
  showPing?: boolean
  label?: string | null
}

type StatusConfig = {
  variant: "default" | "secondary" | "destructive" | "outline"
  className: string
  label?: string
}

export function StatusBadge({ status, className = "", showPing, label }: StatusBadgeProps) {
  const normalizedStatus = status.toUpperCase()

  const map: Record<string, StatusConfig> = {
    // Job Statuses
    QUEUED: { variant: "secondary", className: "bg-secondary text-secondary-foreground" },
    RUNNING: { variant: "outline", className: "border-blue-500/40 text-blue-600 bg-blue-500/10" },
    CANCELLING: {
      variant: "outline",
      className: "border-amber-500/40 text-amber-600 bg-amber-500/10",
      label: "CANCELLING",
    },
    DONE: { variant: "outline", className: "border-green-500/40 text-green-600 bg-green-500/10" },
    FAILED: { variant: "destructive", className: "" },
    CANCELLED: { variant: "outline", className: "border-amber-500/40 text-amber-600 bg-amber-500/10" },

    // Generic States
    SUCCESS: { variant: "outline", className: "border-green-500/40 text-green-600 bg-green-500/10" },
    WARNING: { variant: "outline", className: "border-amber-500/40 text-amber-600 bg-amber-500/10" },
    ERROR: { variant: "destructive", className: "" },
    NEUTRAL: { variant: "outline", className: "text-muted-foreground border-muted-foreground" },

    // URL States
    PENDING: { variant: "secondary", className: "bg-secondary text-secondary-foreground" },
    FETCHING: { variant: "outline", className: "border-blue-500/40 text-blue-600 bg-blue-500/10" },
    FETCHED: { variant: "outline", className: "border-green-500/40 text-green-600 bg-green-500/10" },
    EXTRACTED: { variant: "outline", className: "border-green-500/40 text-green-600 bg-green-500/10" },
    AUDITED: { variant: "outline", className: "border-green-500/40 text-green-600 bg-green-500/10" },
    ACTIONED: { variant: "outline", className: "border-green-500/40 text-green-600 bg-green-500/10" },
    SKIPPED: { variant: "outline", className: "border-amber-500/40 text-amber-600 bg-amber-500/10" },

    // Action States
    PROPOSED: { variant: "secondary", className: "bg-secondary text-secondary-foreground", label: "TO REVIEW" },
    APPROVED: { variant: "outline", className: "border-green-500/40 text-green-600 bg-green-500/10", label: "APPROVED" },
    REJECTED: { variant: "destructive", className: "" },
    APPLIED: { variant: "outline", className: "border-blue-500/40 text-blue-600 bg-blue-500/10", label: "PUBLISHED" },
  }

  const cfg = map[normalizedStatus] ?? { variant: "outline", className: "text-muted-foreground border-muted-foreground" }

  // Auto-detect ping if showPing is undefined. Defaults to true for running/fetching.
  const isRunningState = normalizedStatus === "RUNNING" || normalizedStatus === "FETCHING"
  const shouldPing = showPing !== undefined ? showPing : isRunningState

  return (
    <Badge variant={cfg.variant} className={`text-xs gap-1 whitespace-nowrap ${cfg.className} ${className}`}>
      {shouldPing && isRunningState && (
        <span className="relative flex h-2 w-2 mr-1">
          <span className="animate-ping absolute inline-flex h-full w-full rounded-full bg-blue-400 opacity-75" />
          <span className="relative inline-flex rounded-full h-2 w-2 bg-blue-500" />
        </span>
      )}
      {label || cfg.label || status}
    </Badge>
  )
}
