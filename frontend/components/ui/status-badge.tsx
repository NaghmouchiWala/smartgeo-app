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

// Dark-theme status tones. Each pairs a saturated foreground with a low-alpha
// wash and a hairline of the same hue, so badges read on the near-black canvas.
const TONE = {
  info: "border-[var(--info-line)] text-[var(--info)] bg-[var(--info-bg)]",
  ok: "border-[var(--ok-line)] text-[var(--ok)] bg-[var(--ok-bg)]",
  warn: "border-[var(--warn-line)] text-[var(--warn)] bg-[var(--warn-bg)]",
  neutral: "border-hair-2 text-muted-foreground bg-[rgb(var(--c-fg)/0.04)]",
} as const

export function StatusBadge({ status, className = "", showPing, label }: StatusBadgeProps) {
  const normalizedStatus = status.toUpperCase()

  const map: Record<string, StatusConfig> = {
    // Job Statuses
    QUEUED: { variant: "outline", className: TONE.neutral },
    RUNNING: { variant: "outline", className: TONE.info },
    CANCELLING: {
      variant: "outline",
      className: TONE.warn,
      label: "CANCELLING",
    },
    DONE: { variant: "outline", className: TONE.ok },
    FAILED: { variant: "destructive", className: "" },
    CANCELLED: { variant: "outline", className: TONE.warn },

    // Generic States
    SUCCESS: { variant: "outline", className: TONE.ok },
    WARNING: { variant: "outline", className: TONE.warn },
    ERROR: { variant: "destructive", className: "" },
    NEUTRAL: { variant: "outline", className: TONE.neutral },

    // URL States
    PENDING: { variant: "outline", className: TONE.neutral },
    FETCHING: { variant: "outline", className: TONE.info },
    FETCHED: { variant: "outline", className: TONE.ok },
    EXTRACTED: { variant: "outline", className: TONE.ok },
    AUDITED: { variant: "outline", className: TONE.ok },
    ACTIONED: { variant: "outline", className: TONE.ok },
    SKIPPED: { variant: "outline", className: TONE.warn },

    // Action States
    PROPOSED: { variant: "outline", className: TONE.neutral, label: "TO REVIEW" },
    APPROVED: { variant: "outline", className: TONE.ok, label: "APPROVED" },
    REJECTED: { variant: "destructive", className: "" },
    APPLIED: { variant: "outline", className: TONE.info, label: "PUBLISHED" },
  }

  const cfg = map[normalizedStatus] ?? { variant: "outline", className: TONE.neutral }

  // Auto-detect ping if showPing is undefined. Defaults to true for running/fetching.
  const isRunningState = normalizedStatus === "RUNNING" || normalizedStatus === "FETCHING"
  const shouldPing = showPing !== undefined ? showPing : isRunningState

  return (
    <Badge variant={cfg.variant} className={`text-xs gap-1 whitespace-nowrap ${cfg.className} ${className}`}>
      {shouldPing && isRunningState && (
        <span className="relative flex h-2 w-2 mr-1">
          <span className="animate-ping absolute inline-flex h-full w-full rounded-full bg-[var(--info)] opacity-75" />
          <span className="relative inline-flex rounded-full h-2 w-2 bg-[var(--info)]" />
        </span>
      )}
      {label || cfg.label || status}
    </Badge>
  )
}
