"use client"

import { useCallback, useEffect, useRef, useState } from "react"
import { Card, CardContent, CardDescription, CardHeader, CardTitle } from "@/components/ui/card"
import { Button } from "@/components/ui/button"
import { Badge } from "@/components/ui/badge"
import { Alert, AlertDescription } from "@/components/ui/alert"
import { Skeleton } from "@/components/ui/skeleton"
import { Select, SelectContent, SelectItem, SelectTrigger, SelectValue } from "@/components/ui/select"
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
import { AlertCircle, CheckCircle2, ExternalLink, Loader2, XCircle } from "lucide-react"
import { useToast } from "@/hooks/use-toast"
import {
  connectGscProperty,
  disconnectGsc,
  getGscAuthorizeUrl,
  getGscProperties,
  getGscStatus,
  syncGscData,
} from "@/lib/connections-api"
import type { GscProperty, GscStatus } from "@/lib/connections-types"

interface GscConnectionCardProps {
  projectId: string
}

export function GscConnectionCard({ projectId }: GscConnectionCardProps) {
  const { toast } = useToast()
  const [loading, setLoading] = useState(true)
  const [status, setStatus] = useState<GscStatus>("NOT_CONNECTED")
  const [propertyUrl, setPropertyUrl] = useState<string | undefined>()
  const [lastSyncAt, setLastSyncAt] = useState<string | undefined>()
  const [syncError, setSyncError] = useState<string | undefined>()
  const [syncStartedAt, setSyncStartedAt] = useState<string | undefined>()
  const [properties, setProperties] = useState<GscProperty[]>([])
  const [selectedProperty, setSelectedProperty] = useState<string>("")
  const [loadingProperties, setLoadingProperties] = useState(false)
  const [connecting, setConnecting] = useState(false)
  const [syncing, setSyncing] = useState(false)
  const [disconnecting, setDisconnecting] = useState(false)
  const [showDisconnectDialog, setShowDisconnectDialog] = useState(false)
  const previousSyncingRef = useRef(false)

  const loadStatus = useCallback(async () => {
    setLoading(true)
    const response = await getGscStatus(projectId)
    if (response.error) {
      previousSyncingRef.current = false
      setSyncing(false)
      toast({
        title: "Failed to load GSC status",
        description: response.error,
        variant: "destructive",
      })
      setStatus("NOT_CONNECTED")
    } else if (response.data) {
      const nextSyncing = Boolean(response.data.syncing)
      if (previousSyncingRef.current && !nextSyncing) {
        toast({
          title: response.data.sync_error ? "Sync failed" : "Sync completed",
          description: response.data.sync_error || "Google Search Console data has been refreshed.",
          variant: response.data.sync_error ? "destructive" : "default",
        })
      }
      previousSyncingRef.current = nextSyncing
      setStatus(response.data.status)
      setPropertyUrl(response.data.gsc_property_url)
      setLastSyncAt(response.data.last_sync_at)
      setSyncError(response.data.sync_error)
      setSyncStartedAt(response.data.sync_started_at)
      setSyncing(nextSyncing)
    }
    setLoading(false)
  }, [projectId, toast])

  useEffect(() => {
    void loadStatus()
  }, [loadStatus])

  useEffect(() => {
    if (!syncing) {
      return
    }
    const interval = window.setInterval(() => {
      void loadStatus()
    }, 4000)
    return () => window.clearInterval(interval)
  }, [loadStatus, syncing])

  const handleConnect = async () => {
    const response = await getGscAuthorizeUrl(projectId)
    if (response.error || !response.data) {
      toast({
        title: "Failed to get authorization URL",
        description: response.error || "Unknown error",
        variant: "destructive",
      })
      return
    }
    window.location.href = response.data.authorization_url
  }

  const handleLoadProperties = async () => {
    setLoadingProperties(true)
    const response = await getGscProperties(projectId)
    if (response.error || !response.data) {
      toast({
        title: "Failed to load properties",
        description: response.error || "Unknown error",
        variant: "destructive",
      })
    } else {
      setProperties(response.data.items ?? [])
      if ((response.data.items ?? []).length === 0) {
        toast({
          title: "No properties found",
          description: "No Google Search Console properties available for this account.",
        })
      }
    }
    setLoadingProperties(false)
  }

  const handleConnectProperty = async () => {
    if (!selectedProperty) {
      toast({
        title: "No property selected",
        description: "Please select a property to connect.",
        variant: "destructive",
      })
      return
    }

    setConnecting(true)
    const response = await connectGscProperty(projectId, { gsc_property_url: selectedProperty })
    if (response.error || !response.data) {
      toast({
        title: "Failed to connect property",
        description: response.error || "Unknown error",
        variant: "destructive",
      })
    } else {
      toast({
        title: "Property connected",
        description: `Successfully connected to ${response.data.gsc_property_url ?? selectedProperty}`,
      })
      await loadStatus()
      setProperties([])
      setSelectedProperty("")
    }
    setConnecting(false)
  }

  const handleSync = async () => {
    setSyncing(true)
    const response = await syncGscData(projectId)
    if (response.error || !response.data) {
      previousSyncingRef.current = false
      setSyncing(false)
      toast({
        title: "Sync failed",
        description: response.error || "Unknown error",
        variant: "destructive",
      })
    } else {
      if (response.data.in_progress) {
        previousSyncingRef.current = true
        toast({
          title: "Sync started",
          description: response.data.message || "Google Search Console data is syncing in the background.",
        })
        await loadStatus()
      } else {
        const { rows_fetched, pages_matched, pages_updated, unmatched_urls } = response.data
        toast({
          title: "Sync completed",
          description: `Fetched ${rows_fetched} rows, matched ${pages_matched} pages, updated ${pages_updated} pages, ${unmatched_urls.length} unmatched URLs.`,
        })
        await loadStatus()
      }
    }
  }

  const handleDisconnect = async () => {
    setDisconnecting(true)
    const response = await disconnectGsc(projectId)
    if (response.error) {
      toast({
        title: "Failed to disconnect",
        description: response.error,
        variant: "destructive",
      })
    } else {
      toast({
        title: "Disconnected",
        description: "Google Search Console has been disconnected.",
      })
      await loadStatus()
    }
    setDisconnecting(false)
    setShowDisconnectDialog(false)
  }

  const getStatusBadge = () => {
    if (syncing) {
      return (
        <Badge variant="outline" className="gap-1.5 border-blue-600/20 bg-blue-600/10 text-blue-600">
          <Loader2 className="h-3 w-3 animate-spin" />
          Syncing
        </Badge>
      )
    }
    switch (status) {
      case "CONNECTED":
        return (
          <Badge variant="outline" className="gap-1.5 border-green-600/20 bg-green-600/10 text-green-600">
            <CheckCircle2 className="h-3 w-3" />
            Connected
          </Badge>
        )
      case "ERROR":
        return (
          <Badge variant="outline" className="gap-1.5 border-red-600/20 bg-red-600/10 text-red-600">
            <XCircle className="h-3 w-3" />
            Error
          </Badge>
        )
      case "REVOKED":
        return (
          <Badge variant="outline" className="gap-1.5 border-amber-600/20 bg-amber-600/10 text-amber-600">
            <AlertCircle className="h-3 w-3" />
            Revoked
          </Badge>
        )
      case "EXPIRED":
        return (
          <Badge variant="outline" className="gap-1.5 border-amber-600/20 bg-amber-600/10 text-amber-600">
            <AlertCircle className="h-3 w-3" />
            Expired
          </Badge>
        )
      default:
        return <Badge variant="outline">Not Connected</Badge>
    }
  }

  return (
    <>
      <Card>
        <CardHeader>
          <div className="flex items-center justify-between">
            <div>
              <CardTitle className="text-lg">Google Search Console</CardTitle>
              <CardDescription>Connect your GSC account to sync search performance data</CardDescription>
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
              {status === "NOT_CONNECTED" && (
                <div className="space-y-4">
                  <Alert>
                    <AlertDescription>
                      Connect your Google Search Console account to import search performance metrics.
                    </AlertDescription>
                  </Alert>
                  <Button onClick={handleConnect} className="gap-2">
                    <ExternalLink className="h-4 w-4" />
                    Connect Google
                  </Button>
                </div>
              )}

              {(status === "CONNECTED" || status === "ERROR" || status === "REVOKED" || status === "EXPIRED") && (
                <div className="space-y-4">
                  {propertyUrl && (
                    <div className="rounded-lg border border-border bg-muted/30 p-3 text-sm">
                      <div className="font-medium text-muted-foreground">Connected Property</div>
                      <div className="mt-1 font-mono text-xs">{propertyUrl}</div>
                    </div>
                  )}

                  {lastSyncAt && <div className="text-sm text-muted-foreground">Last synced: {new Date(lastSyncAt).toLocaleString()}</div>}

                  {syncing && (
                    <Alert>
                      <Loader2 className="h-4 w-4 animate-spin" />
                      <AlertDescription>
                        {syncStartedAt
                          ? `Google Search Console sync started ${new Date(syncStartedAt).toLocaleString()}. This can take a bit on larger sites.`
                          : "Google Search Console data is syncing in the background."}
                      </AlertDescription>
                    </Alert>
                  )}

                  {syncError && (
                    <Alert variant="destructive">
                      <AlertDescription>{syncError}</AlertDescription>
                    </Alert>
                  )}

                  <div className="flex flex-wrap gap-2">
                    {status === "CONNECTED" && (
                      <Button onClick={handleSync} disabled={syncing} variant="outline" className="gap-2">
                        {syncing && <Loader2 className="h-4 w-4 animate-spin" />}
                        Sync GSC Data
                      </Button>
                    )}

                    {(status === "REVOKED" || status === "EXPIRED") && (
                      <Button onClick={handleConnect} variant="outline" className="gap-2">
                        <ExternalLink className="h-4 w-4" />
                        Reconnect
                      </Button>
                    )}

                    <Button onClick={() => setShowDisconnectDialog(true)} disabled={disconnecting} variant="outline">
                      Disconnect
                    </Button>
                  </div>

                  {status === "CONNECTED" && properties.length === 0 && (
                    <div className="space-y-2 border-t pt-2">
                      <p className="text-sm text-muted-foreground">Switch to a different property:</p>
                      <Button onClick={handleLoadProperties} disabled={loadingProperties} variant="outline" size="sm" className="gap-2">
                        {loadingProperties && <Loader2 className="h-4 w-4 animate-spin" />}
                        Load Properties
                      </Button>
                    </div>
                  )}

                  {properties.length > 0 && (
                    <div className="space-y-3 border-t pt-2">
                      <div className="space-y-2">
                        <label className="text-sm font-medium">Select Property</label>
                        <Select value={selectedProperty} onValueChange={setSelectedProperty}>
                          <SelectTrigger>
                            <SelectValue placeholder="Choose a property" />
                          </SelectTrigger>
                          <SelectContent>
                            {properties.map((prop) => (
                              <SelectItem key={prop.site_url} value={prop.site_url}>
                                {prop.site_url}
                              </SelectItem>
                            ))}
                          </SelectContent>
                        </Select>
                      </div>
                      <Button onClick={handleConnectProperty} disabled={!selectedProperty || connecting} size="sm" className="gap-2">
                        {connecting && <Loader2 className="h-4 w-4 animate-spin" />}
                        Connect Property
                      </Button>
                    </div>
                  )}
                </div>
              )}
            </>
          )}
        </CardContent>
      </Card>

      <AlertDialog open={showDisconnectDialog} onOpenChange={setShowDisconnectDialog}>
        <AlertDialogContent>
          <AlertDialogHeader>
            <AlertDialogTitle>Disconnect Google Search Console?</AlertDialogTitle>
            <AlertDialogDescription>
              This removes active GSC access for this project. You can reconnect at any time.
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
