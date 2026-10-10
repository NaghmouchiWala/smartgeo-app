"use client"

import type { LucideIcon } from "lucide-react"
import { Button } from "@/components/ui/button"
import {
  Empty,
  EmptyContent,
  EmptyDescription,
  EmptyHeader,
  EmptyMedia,
  EmptyTitle,
} from "@/components/ui/empty"

export function AppEmptyState({
  icon: Icon,
  title,
  description,
  actionLabel,
  onAction,
  actionVariant = "default",
}: {
  icon: LucideIcon
  title: string
  description: string
  actionLabel?: string
  onAction?: () => void
  actionVariant?: "default" | "outline" | "secondary" | "destructive" | "ghost" | "link"
}) {
  return (
    <Empty className="gap-4 border border-hair bg-[rgb(var(--c-fg)/0.02)]">
      <EmptyHeader>
        <EmptyMedia variant="icon" className="rounded-full border-hair bg-[rgb(var(--c-fg)/0.05)] text-[var(--ink-3)]">
          <Icon className="h-5 w-5" />
        </EmptyMedia>
        <EmptyTitle className="text-[var(--ink-1)]">{title}</EmptyTitle>
        <EmptyDescription className="text-[var(--ink-3)]">{description}</EmptyDescription>
      </EmptyHeader>
      {actionLabel && onAction ? (
        <EmptyContent>
          <Button type="button" onClick={onAction} variant={actionVariant}>
            {actionLabel}
          </Button>
        </EmptyContent>
      ) : null}
    </Empty>
  )
}
