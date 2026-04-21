import { fetchJSON } from "./api-client"
import type { AuditHistoryResponse } from "./audit-types"

export async function getPageAuditHistory(pageId: string, limit = 5): Promise<AuditHistoryResponse> {
  const res = await fetchJSON<AuditHistoryResponse>(`/audit/pages/${pageId}/history`, { limit })
  if (res.error) throw new Error(res.error)
  return res.data || { items: [], page_id: pageId, limit, series: [] }
}

export async function getAuditHistoryById(historyId: string, limit = 5): Promise<AuditHistoryResponse> {
  const res = await fetchJSON<AuditHistoryResponse>(`/audit/history/${historyId}`, { limit })
  if (res.error) throw new Error(res.error)
  return res.data || { items: [], page_id: "", limit, series: [] }
}
