"use client"

import { Card, CardContent, CardHeader, CardTitle, CardDescription } from "@/components/ui/card"
import { Button } from "@/components/ui/button"
import { FileText, ArrowRight } from "lucide-react"

interface DashboardPagesTabProps {
  onNavigateToCrawl: () => void
}

export function DashboardPagesTab({ onNavigateToCrawl }: DashboardPagesTabProps) {
  return (
    <div className="space-y-6">
      <Card>
        <CardHeader>
          <div className="flex items-center gap-3">
            <div className="h-10 w-10 rounded-lg bg-primary/10 flex items-center justify-center">
              <FileText className="h-5 w-5 text-primary" />
            </div>
            <div>
              <CardTitle className="text-base font-semibold">Pages Snapshot</CardTitle>
              <CardDescription>Page inventory powered by crawl jobs</CardDescription>
            </div>
          </div>
        </CardHeader>
        <CardContent>
          <p className="text-sm text-muted-foreground leading-relaxed mb-4">
            Pages are now automatically discovered and updated by crawl jobs. Start a site scan to
            build your page inventory, extract SEO data, and generate audit actions for every URL.
          </p>
          <Button onClick={onNavigateToCrawl} size="sm" className="gap-2">
            Go to Crawl
            <ArrowRight className="h-4 w-4" />
          </Button>
        </CardContent>
      </Card>
    </div>
  )
}
