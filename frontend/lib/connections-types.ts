// ── Google Search Console Types ──────────────────────────────────

import type { WritePolicyMode } from "./action-types"

export type GscStatus = "NOT_CONNECTED" | "CONNECTED" | "ERROR" | "REVOKED" | "EXPIRED"

export interface GscStatusResponse {
  status: GscStatus
  gsc_property_url?: string
  last_sync_at?: string
  last_sync_summary?: Record<string, number | string | null>
  sync_error?: string
  syncing?: boolean
  sync_started_at?: string
  scopes?: string[]
}

export interface GscAuthorizeResponse {
  authorization_url: string
}

export interface GscProperty {
  site_url: string
  permission_level: string
}

export interface GscPropertiesResponse {
  items: GscProperty[]
}

export interface GscConnectPayload {
  gsc_property_url: string
}

export interface GscConnectResponse {
  status: GscStatus
  gsc_property_url?: string
}

export interface GscSyncResponse {
  accepted?: boolean
  in_progress?: boolean
  message?: string
  rows_fetched: number
  pages_matched: number
  pages_updated: number
  history_points_written?: number
  chunks_processed?: number
  unmatched_urls: string[]
  start_date?: string
  end_date?: string
}

export interface GscDisconnectResponse {
  status: GscStatus
}

// ── CMS WordPress Types ──────────────────────────────────────────

export type CmsType = "wordpress" | "shopify" | "prestashop"
export type CmsStatus = "CONNECTED" | "ERROR" | "DISCONNECTED" | "NOT_CONNECTED"
export type CmsResourceType = "post" | "page" | "product" | string
export type CmsSyncStatus = "SYNCED" | "STALE" | "ERROR" | string

export interface CmsStatusResponse {
  status: CmsStatus
  cms_type?: CmsType
  base_url?: string
  updated_at?: string
  capabilities?: string[]
  seo_provider?: string
  seo_provider_details?: Record<string, unknown>
  last_sync_at?: string
  sync_error?: string
  companion_installed?: boolean
  companion_compatible?: boolean
  companion_version?: string
  companion_capabilities?: string[]
  companion_error?: string
}

export interface CmsConnectPayload {
  cms_type: CmsType
  base_url: string
  username?: string
  app_password?: string
  access_token?: string
  api_key?: string
  language_id?: number
  shop_id?: number
}

export interface CmsConnectResponse extends CmsStatusResponse {}

export interface CmsSyncResponse {
  total_wp: number
  matched: number
  updated: number
  unmatched: number
  warnings?: string[]
}

export interface CmsMapping {
  page_id: string
  url: string
  cms_type: CmsType
  cms_resource_type: CmsResourceType
  cms_resource_id: string
  cms_resource_slug?: string
  cms_title?: string
  cms_updated_at?: string
  sync_status: CmsSyncStatus
  updated_at?: string
}

export interface CmsMappingsResponse {
  items: CmsMapping[]
  total?: number
  limit: number
  offset: number
}

export interface CmsPreviewChange {
  field: string
  current: string
  proposed: string
  diff: string[]
  action_id: string
  action_type: string
  mode?: WritePolicyMode
  write_target?: string
  warning?: string
  provider?: string
  applies_to_visible_content?: boolean
}

export interface CmsPreviewMetadata {
  page_id?: string
  cms_resource_type?: string
  cms_resource_id?: string
  warnings?: string[]
  last_sync_at?: string
  connection_updated_at?: string
  seo_provider?: string
  companion_version?: string
  companion_installed?: boolean
  companion_compatible?: boolean
  stale_sync?: boolean
  stale_provider?: boolean
}

export interface CmsPreviewResponse {
  changes: CmsPreviewChange[]
  total_changes: number
  safe_to_apply: boolean
  warnings?: string[]
  metadata: CmsPreviewMetadata
}

export interface CmsDisconnectResponse {
  status: CmsStatus
}
