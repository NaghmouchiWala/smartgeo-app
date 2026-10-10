"use client"

import { Plus } from "lucide-react"
import { Button } from "@/components/ui/button"
import {
  Select,
  SelectContent,
  SelectItem,
  SelectTrigger,
  SelectValue,
} from "@/components/ui/select"

export interface ProjectSwitcherOption {
  id: string
  name: string
}

export function ProjectSwitcher({
  projects,
  value,
  onChange,
  onAddWebsite,
  className,
}: {
  projects: ProjectSwitcherOption[]
  value: string | null
  onChange: (projectId: string) => void
  onAddWebsite: () => void
  className?: string
}) {
  return (
    <div className={["flex min-w-0 items-center gap-2", className].filter(Boolean).join(" ")}>
      <Select value={value ?? undefined} onValueChange={onChange}>
        <SelectTrigger className="h-9 min-w-0 flex-1 sm:w-56 sm:flex-none">
          <SelectValue placeholder="Select website" />
        </SelectTrigger>
        <SelectContent>
          {projects.map((project) => (
            <SelectItem key={project.id} value={project.id}>
              {project.name}
            </SelectItem>
          ))}
        </SelectContent>
      </Select>
      <Button variant="outline" size="sm" onClick={onAddWebsite} className="h-9 shrink-0 gap-1.5">
        <Plus className="h-3.5 w-3.5" />
        <span className="hidden sm:inline">Add Website</span>
        <span className="sm:hidden">Add</span>
      </Button>
    </div>
  )
}
