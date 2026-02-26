"use client"

import { useCallback, useEffect, useState } from "react"
import { Card, CardContent, CardDescription, CardHeader, CardTitle } from "@/components/ui/card"
import { Button } from "@/components/ui/button"
import { Badge } from "@/components/ui/badge"
import { Input } from "@/components/ui/input"
import { Label } from "@/components/ui/label"
import { Alert, AlertDescription } from "@/components/ui/alert"
import { Skeleton } from "@/components/ui/skeleton"
import {
  AlertDialog,
  AlertDialogAction,
  AlertDialogCancel,
  AlertDialogContent,
  AlertDialogDescription,
  AlertDialogFooter,
  AlertDialogHeader,
  AlertDialogTitle,
} from "@/components/ui/alert-dialog"
import { CheckCircle2, Eye, EyeOff, Info, Loader2, XCircle } from "lucide-react"
import { useToast } from "@/hooks/use-toast"
import { connectCms, disconnectCms, getCmsStatus, syncCms } from "@/lib/connections-api"
import type { CmsStatus } from "@/lib/connections-types"
import { CmsMappingsTable } from "@/components/cms-mappings-table"

interface CmsConnectionCardProps {
  projectId: string
}

export function CmsConnectionCard({ projectId }: CmsConnectionCardProps) {
  const { toast } = useToast()
  const [loading, setLoading] = useState(true)
  const [status, setStatus] = useState<CmsStatus>("NOT_CONNECTED")
  const [capabilities, setCapabilities] = useState<string[]>([])
  const [lastSyncAt, setLastSyncAt] = useState<string | undefined>()
  const [syncError, setSyncError] = useState<string | undefined>()
  const [connecting, setConnecting] = useState(false)
  const [syncing, setSyncing] = useState(false)
  const [disconnecting, setDisconnecting] = useState(false)
  const [showDisconnectDialog, setShowDisconnectDialog] = useState(false)
  const [showMappings, setShowMappings] = useState(false)

  const [baseUrl, setBaseUrl] = useState("")
  const [username, setUsername] = useState("")
  const [appPassword, setAppPassword] = useState("")
  const [showPassword, setShowPassword] = useState(false)

  const loadStatus = useCallback(async () => {
    setLoading(true)
    const response = await getCmsStatus(projectId)
    if (response.error) {
      setStatus("NOT_CONNECTED")
    } else if (response.data) {
      setStatus(response.data.status)
      setCapabilities(response.data.capabilities || [])
      setLastSyncAt(response.data.last_sync_at)
      setSyncError(response.data.sync_error)
    }
    setLoading(false)
  }, [projectId])

  useEffect(() => {
    void loadStatus()
  }, [loadStatus])

  const handleConnect = async () => {
    if (!baseUrl || !username || !appPassword) {
      toast({
        title: "Missing fields",
        description: "Please fill all fields to connect.",
        variant: "destructive",
      })
      return
    }

    setConnecting(true)
    const response = await connectCms(projectId, {
      cms_type: "wordpress",
      base_url: baseUrl,
      username,
      app_password: appPassword,
    })
    if (response.error || !response.data) {
      toast({
        title: "Connection failed",
        description: response.error || "Unknown error",
        variant: "destructive",
      })
    } else {
      toast({
        title: "CMS connected",
        description: "Successfully connected to WordPress.",
      })
      await loadStatus()
      setBaseUrl("")
      setUsername("")
      setAppPassword("")
    }
    setConnecting(false)
  }

  const handleSync = async () => {
    setSyncing(true)
    const response = await syncCms(projectId)
    if (response.error || !response.data) {
      toast({
        title: "Sync failed",
        description: response.error || "Unknown error",
        variant: "destructive",
      })
    } else {
      const { total_wp, matched, updated, unmatched } = response.data
      toast({
        title: "Sync completed",
        description: `Found ${total_wp} WP pages, matched ${matched}, updated ${updated}, unmatched ${unmatched}.`,
      })
      await loadStatus()
    }
    setSyncing(false)
  }

  const handleDisconnect = async () => {
    setDisconnecting(true)
    const response = await disconnectCms(projectId)
    if (response.error) {
      toast({
        title: "Failed to disconnect",
        description: response.error,
        variant: "destructive",
      })
    } else {
      toast({
        title: "Disconnected",
        description: "WordPress CMS disconnected. Mappings are kept as stale.",
      })
      await loadStatus()
      setShowMappings(false)
    }
    setDisconnecting(false)
    setShowDisconnectDialog(false)
  }

  const getStatusBadge = () => {
    switch (status) {
      case "CONNECTED":
        return (
          <Badge variant="outline" className="gap-1.5 border-green-200 bg-green-50 text-green-700 dark:border-green-900/50 dark:bg-green-900/20 dark:text-green-400">
            <div className="h-2 w-2 rounded-full bg-green-500" />
            Connected
          </Badge>
        )
      case "ERROR":
        return (
          <Badge variant="outline" className="gap-1.5 border-red-200 bg-red-50 text-red-700 dark:border-red-900/50 dark:bg-red-900/20 dark:text-red-400">
            <XCircle className="h-3 w-3" />
            Error
          </Badge>
        )
      case "DISCONNECTED":
        return (
          <Badge variant="outline" className="gap-1.5 border-red-200 bg-red-50 text-red-700 dark:border-red-900/50 dark:bg-red-900/20 dark:text-red-400">
            <div className="h-2 w-2 rounded-full bg-red-500" />
            Disconnected
          </Badge>
        )
      default:
        return (
          <Badge variant="outline" className="gap-1.5 border-red-200 bg-red-50 text-red-700 dark:border-red-900/50 dark:bg-red-900/20 dark:text-red-400">
            <div className="h-2 w-2 rounded-full bg-red-500" />
            Not Connected
          </Badge>
        )
    }
  }

  return (
    <>
      <Card>
        <CardHeader>
          <div className="flex items-center justify-between">
            <div>
              <CardTitle className="text-lg">CMS (WordPress)</CardTitle>
              <CardDescription>Connect to WordPress to sync mappings and preview changes.</CardDescription>
            </div>
            {!loading && getStatusBadge()}
          </div>
        </CardHeader>
        <CardContent className="space-y-4">
          {loading ? (
            <div className="space-y-2">
              <Skeleton className="h-10 w-full" />
              <Skeleton className="h-10 w-full" />
            </div>
          ) : (
            <>
              {(status === "NOT_CONNECTED" || status === "DISCONNECTED") && (
                <div className="space-y-4">
                  <Alert className="border-none bg-blue-50 text-blue-800 dark:bg-blue-950/30 dark:text-blue-300 flex items-start gap-3">
                    <Info className="h-4 w-4 mt-0.5 shrink-0 text-blue-600 dark:text-blue-400" />
                    <AlertDescription>
                      We require write access to apply your SEO optimizations, but absolutely no content is modified or published without your explicit click.
                    </AlertDescription>
                  </Alert>

                  <form
                    className="space-y-3"
                    onSubmit={(e) => {
                      e.preventDefault()
                      void handleConnect()
                    }}
                  >
                    <div className="space-y-2">
                      <Label htmlFor="cms-base-url">WordPress Site URL</Label>
                      <Input
                        id="cms-base-url"
                        type="url"
                        autoComplete="url"
                        placeholder="https://example.com"
                        value={baseUrl}
                        onChange={(e) => setBaseUrl(e.target.value)}
                      />
                    </div>
                    <div className="space-y-2">
                      <Label htmlFor="cms-username">Username</Label>
                      <Input
                        id="cms-username"
                        type="text"
                        autoComplete="username"
                        placeholder="admin"
                        value={username}
                        onChange={(e) => setUsername(e.target.value)}
                      />
                    </div>
                    <div className="space-y-2">
                      <Label htmlFor="cms-password">Application Password</Label>
                      <div className="relative">
                        <Input
                          id="cms-password"
                          type={showPassword ? "text" : "password"}
                          autoComplete="current-password"
                          placeholder="xxxx xxxx xxxx xxxx xxxx xxxx"
                          value={appPassword}
                          onChange={(e) => setAppPassword(e.target.value)}
                          className="pr-10 font-mono text-sm"
                        />
                        <button
                          type="button"
                          onClick={() => setShowPassword(!showPassword)}
                          className="absolute right-3 top-1/2 -translate-y-1/2 text-muted-foreground hover:text-foreground focus:outline-none"
                          aria-label={showPassword ? "Hide password" : "Show password"}
                        >
                          {showPassword ? <EyeOff className="h-4 w-4" /> : <Eye className="h-4 w-4" />}
                        </button>
                      </div>
                      <p className="text-xs text-muted-foreground">Create it in WordPress: Users → Profile → Application Passwords.</p>
                    </div>
                    <Button type="submit" disabled={connecting} className="gap-2">
                      {connecting && <Loader2 className="h-4 w-4 animate-spin" />}
                      Connect WordPress
                    </Button>
                  </form>
                </div>
              )}

              {(status === "CONNECTED" || status === "ERROR") && (
                <div className="space-y-4">
                  {capabilities.length > 0 && (
                    <div className="rounded-lg border border-border bg-muted/30 p-3 text-sm">
                      <div className="font-medium text-muted-foreground">Capabilities</div>
                      <div className="mt-1 flex flex-wrap gap-1">
                        {capabilities.map((cap) => (
                          <Badge key={cap} variant="secondary" className="text-xs">
                            {cap}
                          </Badge>
                        ))}
                      </div>
                    </div>
                  )}

                  {lastSyncAt && <div className="text-sm text-muted-foreground">Last synced: {new Date(lastSyncAt).toLocaleString()}</div>}

                  {syncError && (
                    <Alert variant="destructive">
                      <AlertDescription>{syncError}</AlertDescription>
                    </Alert>
                  )}

                  <div className="flex flex-wrap gap-2">
                    {status === "CONNECTED" && (
                      <>
                        <Button onClick={handleSync} disabled={syncing} variant="outline" className="gap-2">
                          {syncing && <Loader2 className="h-4 w-4 animate-spin" />}
                          Sync CMS Pages
                        </Button>
                        <Button onClick={() => setShowMappings(!showMappings)} variant="outline" className="gap-2">
                          <Eye className="h-4 w-4" />
                          {showMappings ? "Hide" : "View"} Mappings
                        </Button>
                      </>
                    )}
                    <Button onClick={() => setShowDisconnectDialog(true)} disabled={disconnecting} variant="outline">
                      Disconnect
                    </Button>
                  </div>
                </div>
              )}
            </>
          )}
        </CardContent>
      </Card>

      {showMappings && status === "CONNECTED" && <CmsMappingsTable projectId={projectId} />}

      <AlertDialog open={showDisconnectDialog} onOpenChange={setShowDisconnectDialog}>
        <AlertDialogContent>
          <AlertDialogHeader>
            <AlertDialogTitle>Disconnect WordPress CMS?</AlertDialogTitle>
            <AlertDialogDescription>
              This will disconnect CMS credentials. Existing mappings remain and are marked stale.
            </AlertDialogDescription>
          </AlertDialogHeader>
          <AlertDialogFooter>
            <AlertDialogCancel>Cancel</AlertDialogCancel>
            <AlertDialogAction onClick={handleDisconnect} disabled={disconnecting}>
              {disconnecting && <Loader2 className="mr-2 h-4 w-4 animate-spin" />}
              Disconnect
            </AlertDialogAction>
          </AlertDialogFooter>
        </AlertDialogContent>
      </AlertDialog>
    </>
  )
}
