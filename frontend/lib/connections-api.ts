import { fetchJSON } from "./api-client"
import { getToken } from "./auth"
import type {
  CmsConnectPayload,
  CmsConnectResponse,
  CmsDisconnectResponse,
  CmsMappingsResponse,
  CmsPreviewResponse,
  CmsStatusResponse,
  CmsSyncResponse,
  GscAuthorizeResponse,
  GscConnectPayload,
  GscConnectResponse,
  GscDisconnectResponse,
  GscPropertiesResponse,
  GscStatusResponse,
  GscSyncResponse,
} from "./connections-types"

// ── Google Search Console API ────────────────────────────────────

export async function getGscAuthorizeUrl(projectId: string) {
  return fetchJSON<GscAuthorizeResponse>("/auth/google/authorize", { project_id: projectId })
}

export async function getGscStatus(projectId: string) {
  return fetchJSON<GscStatusResponse>(`/projects/${projectId}/gsc/status`)
}

export async function getGscProperties(projectId: string) {
  return fetchJSON<GscPropertiesResponse>(`/projects/${projectId}/gsc/properties`)
}

export async function connectGscProperty(projectId: string, payload: GscConnectPayload) {
  return fetchJSON<GscConnectResponse>(`/projects/${projectId}/gsc/connect`, undefined, {
    method: "POST",
    body: payload,
  })
}

export async function syncGscData(projectId: string) {
  return fetchJSON<GscSyncResponse>(`/projects/${projectId}/gsc/sync`, undefined, {
    method: "POST",
  })
}

export async function disconnectGsc(projectId: string) {
  return fetchJSON<GscDisconnectResponse>(`/projects/${projectId}/gsc/disconnect`, undefined, {
    method: "DELETE",
  })
}

// ── CMS WordPress API ────────────────────────────────────────────

export async function connectCms(projectId: string, payload: CmsConnectPayload) {
  return fetchJSON<CmsConnectResponse>(`/projects/${projectId}/cms/connect`, undefined, {
    method: "POST",
    body: payload,
  })
}

export async function getCmsStatus(projectId: string) {
  return fetchJSON<CmsStatusResponse>(`/projects/${projectId}/cms/status`)
}

export async function refreshCmsCompanion(projectId: string) {
  return fetchJSON<CmsStatusResponse>(`/projects/${projectId}/cms/companion/refresh`, undefined, {
    method: "POST",
  })
}

export async function syncCms(projectId: string) {
  return fetchJSON<CmsSyncResponse>(`/projects/${projectId}/cms/sync`, undefined, {
    method: "POST",
    timeoutMs: 600_000,
  })
}

export async function getCmsMappings(projectId: string, limit = 20, offset = 0) {
  return fetchJSON<CmsMappingsResponse>(`/projects/${projectId}/cms/mappings`, { limit, offset })
}

export async function getCmsPreview(projectId: string, pageId: string) {
  return fetchJSON<CmsPreviewResponse>(`/projects/${projectId}/cms/preview/${pageId}`)
}

export async function disconnectCms(projectId: string) {
  return fetchJSON<CmsDisconnectResponse>(`/projects/${projectId}/cms/disconnect`, undefined, {
    method: "DELETE",
  })
}

export async function downloadCmsCompanion(projectId: string): Promise<void> {
  const token = getToken()
  if (!token) {
    throw new Error("Missing auth token")
  }

  const baseUrl = process.env.NEXT_PUBLIC_API_BASE_URL || "http://127.0.0.1:8000"
  const response = await fetch(`${baseUrl}/projects/${projectId}/cms/companion/download`, {
    method: "GET",
    headers: {
      Authorization: `Bearer ${token}`,
    },
  })
  if (!response.ok) {
    const detail = await response.text()
    throw new Error(detail || `Download failed with HTTP ${response.status}`)
  }

  const blob = await response.blob()
  const url = window.URL.createObjectURL(blob)
  const link = document.createElement("a")
  link.href = url
  link.download = "smartgeo-companion.zip"
  document.body.appendChild(link)
  link.click()
  link.remove()
  window.URL.revokeObjectURL(url)
}
