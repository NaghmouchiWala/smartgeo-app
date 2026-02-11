"use client"

import { useEffect } from "react"
import { useSearchParams } from "next/navigation"
import { Alert, AlertDescription } from "@/components/ui/alert"
import { CheckCircle2, XCircle } from "lucide-react"
import { useToast } from "@/hooks/use-toast"
import { CmsConnectionCard } from "@/components/cms-connection-card"
import { GscConnectionCard } from "@/components/gsc-connection-card"

interface DashboardConnectionsTabProps {
  projectId: string
}

export function DashboardConnectionsTab({ projectId }: DashboardConnectionsTabProps) {
  const searchParams = useSearchParams()
  const { toast } = useToast()

  useEffect(() => {
    const oauthStatus = searchParams?.get("oauth")
    const reason = searchParams?.get("reason")
    const provider = searchParams?.get("provider")

    if (oauthStatus === "success" && provider === "google") {
      toast({
        title: "Google connected",
        description: "Successfully connected to Google. You can now select a property.",
      })
    } else if (oauthStatus === "error" && provider === "google") {
      toast({
        title: "Google connection failed",
        description: reason || "An error occurred during authentication.",
        variant: "destructive",
      })
    }
  }, [searchParams, toast])

  return (
    <div className="space-y-6 p-6">
      <div>
        <h2 className="text-2xl font-bold">Connections</h2>
        <p className="mt-1 text-muted-foreground">Connect Google Search Console and WordPress CMS integrations.</p>
      </div>

      {searchParams?.get("oauth") && (
        <Alert variant={searchParams.get("oauth") === "success" ? "default" : "destructive"}>
          {searchParams.get("oauth") === "success" ? <CheckCircle2 className="h-4 w-4" /> : <XCircle className="h-4 w-4" />}
          <AlertDescription>
            {searchParams.get("oauth") === "success"
              ? `Successfully authenticated with ${searchParams.get("provider") || "provider"}.`
              : `Authentication failed: ${searchParams.get("reason") || "Unknown error"}`}
          </AlertDescription>
        </Alert>
      )}

      <div className="space-y-6">
        <GscConnectionCard projectId={projectId} />
        <CmsConnectionCard projectId={projectId} />
      </div>
    </div>
  )
}
