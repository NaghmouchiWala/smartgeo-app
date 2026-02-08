import { Suspense } from "react"
import { Skeleton } from "@/components/ui/skeleton"
import { DashboardContent } from "@/components/dashboard-content"

export default function DashboardPage() {
  return (
    <Suspense fallback={<DashboardSkeleton />}>
      <DashboardContent />
    </Suspense>
  )
}

function DashboardSkeleton() {
  return (
    <div className="flex h-screen bg-background">
      <div className="w-64 hidden lg:flex flex-col border-r border-border">
        <Skeleton className="h-20" />
        <div className="flex-1 p-4 space-y-2">
          {Array.from({ length: 6 }).map((_, i) => (
            <Skeleton key={i} className="h-10 w-full" />
          ))}
        </div>
      </div>
      <div className="flex-1 flex flex-col">
        <Skeleton className="h-16 border-b" />
        <div className="flex-1 p-8">
          <Skeleton className="h-96 w-full" />
        </div>
      </div>
    </div>
  )
}