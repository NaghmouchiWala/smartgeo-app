"use client"

import { useCallback, useEffect, useState } from "react"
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
import { Alert, AlertDescription } from "@/components/ui/alert"
import { Badge } from "@/components/ui/badge"
import { Button } from "@/components/ui/button"
import { Card, CardContent, CardDescription, CardHeader, CardTitle } from "@/components/ui/card"
import { Input } from "@/components/ui/input"
import { Label } from "@/components/ui/label"
import { Select, SelectContent, SelectItem, SelectTrigger, SelectValue } from "@/components/ui/select"
import { Skeleton } from "@/components/ui/skeleton"
import { useToast } from "@/hooks/use-toast"
import { connectCms, disconnectCms, downloadCmsCompanion, getCmsStatus, refreshCmsCompanion, syncCms } from "@/lib/connections-api"
import { formatCapabilityLabel } from "@/lib/cms-copy"
import type { CmsStatus, CmsType } from "@/lib/connections-types"
import { CmsMappingsTable } from "@/components/cms-mappings-table"
import { Download, Eye, EyeOff, Info, Loader2, RefreshCcw, XCircle } from "lucide-react"

interface CmsConnectionCardProps {
  projectId: string
}

export function CmsConnectionCard({ projectId }: CmsConnectionCardProps) {
  const { toast } = useToast()
  const [loading, setLoading] = useState(true)
  const [status, setStatus] = useState<CmsStatus>("NOT_CONNECTED")
  const [cmsType, setCmsType] = useState<CmsType>("wordpress")
  const [capabilities, setCapabilities] = useState<string[]>([])
  const [companionInstalled, setCompanionInstalled] = useState(false)
  const [companionCompatible, setCompanionCompatible] = useState(false)
  const [companionVersion, setCompanionVersion] = useState<string | undefined>()
  const [companionCapabilities, setCompanionCapabilities] = useState<string[]>([])
  const [companionError, setCompanionError] = useState<string | undefined>()
  const [lastSyncAt, setLastSyncAt] = useState<string | undefined>()
  const [syncError, setSyncError] = useState<string | undefined>()
  const [connecting, setConnecting] = useState(false)
  const [syncing, setSyncing] = useState(false)
  const [disconnecting, setDisconnecting] = useState(false)
  const [connectError, setConnectError] = useState<string | undefined>()
  const [showDisconnectDialog, setShowDisconnectDialog] = useState(false)
  const [showMappings, setShowMappings] = useState(false)
  const [baseUrl, setBaseUrl] = useState("")
  const [username, setUsername] = useState("")
  const [appPassword, setAppPassword] = useState("")
  const [accessToken, setAccessToken] = useState("")
  const [apiKey, setApiKey] = useState("")
  const [languageId, setLanguageId] = useState("")
  const [shopId, setShopId] = useState("")
  const [showSecret, setShowSecret] = useState(false)
  const [refreshingCompanion, setRefreshingCompanion] = useState(false)
  const [downloadingCompanion, setDownloadingCompanion] = useState(false)
  const [mappingsRefreshKey, setMappingsRefreshKey] = useState(0)

  const cmsLabel = cmsType === "shopify" ? "Shopify" : cmsType === "prestashop" ? "PrestaShop" : "WordPress"

  const loadStatus = useCallback(async () => {
    setLoading(true)
    const response = await getCmsStatus(projectId)
    if (response.error) {
      setStatus("NOT_CONNECTED")
      setCapabilities([])
      setCompanionInstalled(false)
      setCompanionCompatible(false)
      setCompanionVersion(undefined)
      setCompanionCapabilities([])
      setCompanionError(undefined)
      setLastSyncAt(undefined)
      setSyncError(undefined)
      setConnectError(undefined)
    } else if (response.data) {
      setStatus(response.data.status)
      if (response.data.cms_type) {
        setCmsType(response.data.cms_type)
      }
      setCapabilities(response.data.capabilities || [])
      setCompanionInstalled(Boolean(response.data.companion_installed))
      setCompanionCompatible(Boolean(response.data.companion_compatible))
      setCompanionVersion(response.data.companion_version)
      setCompanionCapabilities(response.data.companion_capabilities || [])
      setCompanionError(response.data.companion_error)
      setLastSyncAt(response.data.last_sync_at)
      setSyncError(response.data.sync_error)
    }
    setLoading(false)
  }, [projectId])

  const handleRefreshCompanion = async () => {
    setRefreshingCompanion(true)
    const response = await refreshCmsCompanion(projectId)
    if (response.error || !response.data) {
      toast({
        title: "SmartGEO Companion refresh failed",
        description: response.error || "Unknown error",
        variant: "destructive",
      })
    } else {
      toast({
        title: "SmartGEO Companion status updated",
        description: response.data.companion_installed
          ? "SmartGEO Companion detected successfully."
          : "SmartGEO Companion is not installed on this site yet.",
      })
      await loadStatus()
    }
    setRefreshingCompanion(false)
  }

  const handleDownloadCompanion = async () => {
    setDownloadingCompanion(true)
    try {
      await downloadCmsCompanion(projectId)
      toast({
        title: "SmartGEO Companion downloaded",
        description: "Install the ZIP in WordPress, then click Re-check Companion.",
      })
    } catch (error) {
      toast({
        title: "Download failed",
        description: error instanceof Error ? error.message : "Unknown error",
        variant: "destructive",
      })
    } finally {
      setDownloadingCompanion(false)
    }
  }

  useEffect(() => {
    void loadStatus()
  }, [loadStatus])

  const handleConnect = async () => {
    const requiresWordPressCredentials = cmsType === "wordpress"
    const requiresShopifyToken = cmsType === "shopify"
    const requiresPrestashopKey = cmsType === "prestashop"
    if (
      !baseUrl
      || (requiresWordPressCredentials && (!username || !appPassword))
      || (requiresShopifyToken && !accessToken)
      || (requiresPrestashopKey && !apiKey)
    ) {
      toast({
        title: "Missing fields",
        description: "Please fill all required fields to connect.",
        variant: "destructive",
      })
      setConnectError("Fill in the site URL and the required credentials before connecting.")
      return
    }

    setConnectError(undefined)
    setConnecting(true)
    const response = await connectCms(projectId, {
      cms_type: cmsType,
      base_url: baseUrl,
      username: requiresWordPressCredentials ? username : undefined,
      app_password: requiresWordPressCredentials ? appPassword : undefined,
      access_token: requiresShopifyToken ? accessToken : undefined,
      api_key: requiresPrestashopKey ? apiKey : undefined,
      language_id: requiresPrestashopKey && languageId ? Number(languageId) : undefined,
      shop_id: requiresPrestashopKey && shopId ? Number(shopId) : undefined,
    })
    if (response.error || !response.data) {
      const message = response.error || "Unknown error"
      setConnectError(message)
      toast({
        title: "Connection failed",
        description: message,
        variant: "destructive",
      })
    } else {
      setConnectError(undefined)
      toast({
        title: "CMS connected",
        description: `Successfully connected to ${cmsLabel}.`,
      })
      await loadStatus()
      setBaseUrl("")
      setUsername("")
      setAppPassword("")
      setAccessToken("")
      setApiKey("")
      setLanguageId("")
      setShopId("")
      setShowSecret(false)
    }
    setConnecting(false)
  }

  const handleSync = async () => {
    setSyncing(true)
    const response = await syncCms(projectId)
    if (response.error || !response.data) {
      const message = response.error || "Unknown error"
      setSyncError(message)
      toast({
        title: "Sync failed",
        description: message,
        variant: "destructive",
      })
    } else {
      const { total_wp, matched, updated, unmatched } = response.data
      const warnings = response.data.warnings || []
      const warningCopy = warnings.length > 0 ? ` ${warnings[0]}` : ""
      setSyncError(undefined)
      toast({
        title: warnings.length > 0 ? "Sync completed with a warning" : "Sync completed",
        description:
          updated > 0
            ? `We checked ${total_wp} items in your site and linked ${updated} page${updated !== 1 ? "s" : ""} to your project. ${unmatched} item${unmatched !== 1 ? "s were" : " was"} not linked because no matching page was found in this project yet.${warningCopy}`
            : `We checked ${total_wp} items in your site, but none could be linked to this project yet. ${unmatched} item${unmatched !== 1 ? "s were" : " was"} found without a matching page in this project.${warningCopy}`,
      })
      setMappingsRefreshKey((prev) => prev + 1)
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
        description: "CMS disconnected. Mappings are kept as stale.",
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
              <CardTitle className="text-lg">CMS Integration</CardTitle>
              <CardDescription>Connect your CMS to sync content and prepare previews. Nothing is published from this step.</CardDescription>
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
                  <Alert className="flex items-start gap-3 border-none bg-blue-50 text-blue-800 dark:bg-blue-950/30 dark:text-blue-300">
                    <Info className="mt-0.5 h-4 w-4 shrink-0 text-blue-600 dark:text-blue-400" />
                    <AlertDescription>
                      This connection only checks access and syncs content for review. SmartGEO does not modify your site during connection or sync.
                    </AlertDescription>
                  </Alert>
                  {connectError && (
                    <Alert variant="destructive">
                      <AlertDescription className="break-words">{connectError}</AlertDescription>
                    </Alert>
                  )}

                  <form
                    className="space-y-3"
                    onSubmit={(e) => {
                      e.preventDefault()
                      void handleConnect()
                    }}
                  >
                    <div className="space-y-2">
                      <Label htmlFor="cms-type">CMS</Label>
                      <Select value={cmsType} onValueChange={(value) => setCmsType(value as CmsType)}>
                        <SelectTrigger id="cms-type">
                          <SelectValue />
                        </SelectTrigger>
                        <SelectContent>
                          <SelectItem value="wordpress">WordPress</SelectItem>
                          <SelectItem value="shopify">Shopify</SelectItem>
                          <SelectItem value="prestashop">PrestaShop</SelectItem>
                        </SelectContent>
                      </Select>
                    </div>
                    <div className="space-y-2">
                      <Label htmlFor="cms-base-url">
                        {cmsType === "shopify" ? "Shopify Store URL" : cmsType === "prestashop" ? "PrestaShop Store URL" : "Site URL"}
                      </Label>
                      <Input
                        id="cms-base-url"
                        type="url"
                        autoComplete="url"
                        placeholder={
                          cmsType === "shopify"
                            ? "https://store.myshopify.com"
                            : cmsType === "prestashop"
                              ? "https://shop.example.com"
                              : "https://example.com"
                        }
                        value={baseUrl}
                        onChange={(e) => {
                          setBaseUrl(e.target.value)
                          setConnectError(undefined)
                        }}
                      />
                      <p className="text-xs text-muted-foreground">
                        Use the same site as the project selected in the top-right menu.
                      </p>
                    </div>

                    {cmsType === "wordpress" && (
                      <>
                        <div className="space-y-2">
                          <Label htmlFor="cms-username">WordPress username</Label>
                          <Input
                            id="cms-username"
                            type="text"
                            autoComplete="username"
                            placeholder="wordpress-login"
                            value={username}
                            onChange={(e) => {
                              setUsername(e.target.value)
                              setConnectError(undefined)
                            }}
                          />
                          <p className="text-xs text-muted-foreground">
                            Use the real WordPress account login. The application password name, for example SmartGEO, is not the username.
                          </p>
                        </div>
                        <div className="space-y-2">
                          <Label htmlFor="cms-password">WordPress application password</Label>
                          <div className="relative">
                            <Input
                              id="cms-password"
                              type={showSecret ? "text" : "password"}
                              autoComplete="current-password"
                              placeholder="xxxx xxxx xxxx xxxx xxxx xxxx"
                              value={appPassword}
                              onChange={(e) => {
                                setAppPassword(e.target.value)
                                setConnectError(undefined)
                              }}
                              className="pr-10 font-mono text-sm"
                            />
                            <button
                              type="button"
                              onClick={() => setShowSecret(!showSecret)}
                              className="absolute right-3 top-1/2 -translate-y-1/2 text-muted-foreground hover:text-foreground focus:outline-none"
                              aria-label={showSecret ? "Hide password" : "Show password"}
                            >
                              {showSecret ? <EyeOff className="h-4 w-4" /> : <Eye className="h-4 w-4" />}
                            </button>
                          </div>
                          <p className="text-xs text-muted-foreground">
                            Paste the generated password value shown by WordPress. The label you typed before generating it is not the password.
                          </p>
                        </div>
                      </>
                    )}

                    {cmsType === "shopify" && (
                      <div className="space-y-2">
                        <Label htmlFor="cms-token">Admin API Access Token</Label>
                        <div className="relative">
                          <Input
                            id="cms-token"
                            type={showSecret ? "text" : "password"}
                            autoComplete="off"
                            placeholder="shpat_..."
                            value={accessToken}
                            onChange={(e) => setAccessToken(e.target.value)}
                            className="pr-10 font-mono text-sm"
                          />
                          <button
                            type="button"
                            onClick={() => setShowSecret(!showSecret)}
                            className="absolute right-3 top-1/2 -translate-y-1/2 text-muted-foreground hover:text-foreground focus:outline-none"
                            aria-label={showSecret ? "Hide token" : "Show token"}
                          >
                            {showSecret ? <EyeOff className="h-4 w-4" /> : <Eye className="h-4 w-4" />}
                          </button>
                        </div>
                        <p className="text-xs text-muted-foreground">Create a custom app in Shopify admin and use its Admin API access token.</p>
                      </div>
                    )}

                    {cmsType === "prestashop" && (
                      <>
                        <div className="space-y-2">
                          <Label htmlFor="cms-api-key">Webservice API Key</Label>
                          <div className="relative">
                            <Input
                              id="cms-api-key"
                              type={showSecret ? "text" : "password"}
                              autoComplete="off"
                              placeholder="prestashop-webservice-key"
                              value={apiKey}
                              onChange={(e) => setApiKey(e.target.value)}
                              className="pr-10 font-mono text-sm"
                            />
                            <button
                              type="button"
                              onClick={() => setShowSecret(!showSecret)}
                              className="absolute right-3 top-1/2 -translate-y-1/2 text-muted-foreground hover:text-foreground focus:outline-none"
                              aria-label={showSecret ? "Hide API key" : "Show API key"}
                            >
                              {showSecret ? <EyeOff className="h-4 w-4" /> : <Eye className="h-4 w-4" />}
                            </button>
                          </div>
                          <p className="text-xs text-muted-foreground">
                            Enable PrestaShop webservice over HTTPS and grant GET/PUT permissions on products and CMS pages.
                          </p>
                        </div>
                        <div className="grid gap-3 sm:grid-cols-2">
                          <div className="space-y-2">
                            <Label htmlFor="cms-language-id">Language ID (optional)</Label>
                            <Input
                              id="cms-language-id"
                              type="number"
                              inputMode="numeric"
                              min={1}
                              placeholder="1"
                              value={languageId}
                              onChange={(e) => setLanguageId(e.target.value)}
                            />
                          </div>
                          <div className="space-y-2">
                            <Label htmlFor="cms-shop-id">Shop ID (optional)</Label>
                            <Input
                              id="cms-shop-id"
                              type="number"
                              inputMode="numeric"
                              min={1}
                              placeholder="1"
                              value={shopId}
                              onChange={(e) => setShopId(e.target.value)}
                            />
                          </div>
                        </div>
                      </>
                    )}

                    <Button type="submit" disabled={connecting} className="gap-2">
                      {connecting && <Loader2 className="h-4 w-4 animate-spin" />}
                      Connect {cmsLabel}
                    </Button>
                  </form>
                </div>
              )}

              {(status === "CONNECTED" || status === "ERROR") && (
                <div className="space-y-4">
                  {capabilities.length > 0 && (
                    <div className="rounded-lg border border-border bg-muted/30 p-3 text-sm">
                      <div className="font-medium text-muted-foreground">Available features</div>
                      <div className="mt-1 flex flex-wrap gap-1">
                            {capabilities.map((cap) => (
                          <Badge key={cap} variant="secondary" className="text-xs">
                            {formatCapabilityLabel(cap)}
                          </Badge>
                        ))}
                      </div>
                    </div>
                  )}

                  {lastSyncAt && <div className="text-sm text-muted-foreground">Last synced: {new Date(lastSyncAt).toLocaleString()}</div>}

                  {syncError && (
                    <Alert variant="destructive">
                      <AlertDescription className="break-words">{syncError}</AlertDescription>
                    </Alert>
                  )}

                  {cmsType === "wordpress" && (
                    <div className="rounded-xl border border-border/60 bg-muted/20 p-4 space-y-4">
                      <div className="flex flex-col gap-3 sm:flex-row sm:items-start sm:justify-between">
                        <div className="space-y-1">
                          <div className="flex items-center gap-2">
                            <span className="text-sm font-semibold">SmartGEO Companion</span>
                            {companionInstalled ? (
                              <Badge
                                variant="outline"
                                className={
                                  companionCompatible
                                    ? "border-green-200 bg-green-50 text-green-700"
                                    : "border-amber-200 bg-amber-50 text-amber-700"
                                }
                              >
                                {companionCompatible ? "Installed" : "Needs attention"}
                              </Badge>
                            ) : (
                              <Badge variant="outline" className="border-slate-200 bg-slate-50 text-slate-700">
                                Not installed
                              </Badge>
                            )}
                          </div>
                          <p className="text-sm text-muted-foreground">
                            Enables WordPress-safe SEO updates for supported meta descriptions and FAQ publishing.
                          </p>
                          {companionVersion && (
                            <p className="text-xs text-muted-foreground">Version {companionVersion}</p>
                          )}
                        </div>
                        <div className="flex flex-wrap gap-2">
                          <Button
                            type="button"
                            variant="outline"
                            size="sm"
                            className="gap-2"
                            onClick={() => void handleDownloadCompanion()}
                            disabled={downloadingCompanion}
                          >
                            {downloadingCompanion ? <Loader2 className="h-4 w-4 animate-spin" /> : <Download className="h-4 w-4" />}
                            Download ZIP
                          </Button>
                          <Button
                            type="button"
                            variant="outline"
                            size="sm"
                            className="gap-2"
                            onClick={() => void handleRefreshCompanion()}
                            disabled={refreshingCompanion}
                          >
                            {refreshingCompanion ? <Loader2 className="h-4 w-4 animate-spin" /> : <RefreshCcw className="h-4 w-4" />}
                            Re-check Companion
                          </Button>
                        </div>
                      </div>

                      {companionError && (
                        <Alert variant="destructive">
                          <AlertDescription>{companionError}</AlertDescription>
                        </Alert>
                      )}

                      {companionCapabilities.length > 0 && (
                        <div className="flex flex-wrap gap-2">
                          {companionCapabilities.map((capability) => (
                            <Badge key={capability} variant="secondary" className="text-xs">
                              {formatCapabilityLabel(capability)}
                            </Badge>
                          ))}
                        </div>
                      )}

                      <div className="rounded-lg border border-dashed border-border bg-background/60 p-3 text-xs text-muted-foreground space-y-1">
                        <p>Install steps:</p>
                        <p>1. Download the ZIP.</p>
                        <p>2. Upload it in WordPress under Plugins &gt; Add New &gt; Upload Plugin.</p>
                        <p>3. Activate the plugin, then click Re-check Companion here.</p>
                      </div>
                    </div>
                  )}

                  <div className="flex flex-wrap gap-2">
                    {status === "CONNECTED" && (
                      <>
                        <Button onClick={handleSync} disabled={syncing} variant="outline" className="gap-2">
                          {syncing && <Loader2 className="h-4 w-4 animate-spin" />}
                          {syncing ? "Syncing CMS Content..." : "Sync CMS Content"}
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
                  {syncing && (
                    <p className="text-sm text-muted-foreground">
                      Large WooCommerce sites can take several minutes to sync. Please keep this page open until the sync finishes.
                    </p>
                  )}
                </div>
              )}
            </>
          )}
        </CardContent>
      </Card>

      {showMappings && status === "CONNECTED" && <CmsMappingsTable projectId={projectId} refreshKey={mappingsRefreshKey} />}

      <AlertDialog open={showDisconnectDialog} onOpenChange={setShowDisconnectDialog}>
        <AlertDialogContent>
          <AlertDialogHeader>
            <AlertDialogTitle>Disconnect CMS?</AlertDialogTitle>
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
