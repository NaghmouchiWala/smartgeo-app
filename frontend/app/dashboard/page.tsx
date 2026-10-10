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
    <div className="dash-shell flex h-screen">
      <div className="dash-rail w-64 hidden lg:flex flex-col">
        <Skeleton className="h-24 rounded-none border-b border-hair" />
        <div className="flex-1 px-4 py-6 space-y-2">
          {Array.from({ length: 6 }).map((_, i) => (
            <Skeleton key={i} className="h-11 w-full rounded-[var(--r-2)]" />
          ))}
        </div>
      </div>
      <div className="flex-1 flex flex-col">
        <Skeleton className="h-16 rounded-none border-b border-hair" />
        <div className="flex-1 p-6">
          <Skeleton className="h-96 w-full rounded-[var(--r-3)]" />
        </div>
      </div>
    </div>
  )
}