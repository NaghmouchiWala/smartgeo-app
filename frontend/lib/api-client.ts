import { getToken, logout } from './auth'

const API_BASE_URL = process.env.NEXT_PUBLIC_API_BASE_URL || 'http://127.0.0.1:8000'
const GET_RESPONSE_CACHE_TTL_MS = 1500

const inflightGetRequests = new Map<string, Promise<ApiResponse<unknown>>>()
const recentGetResponses = new Map<string, { expiresAt: number; response: ApiResponse<unknown> }>()

export interface FetchOptions {
  method?: 'GET' | 'POST' | 'PUT' | 'DELETE'
  headers?: Record<string, string>
  body?: unknown
  timeoutMs?: number
  signal?: AbortSignal
  autoLogoutOn401?: boolean
}

export interface ApiResponse<T> {
  data: T | null
  error: string | null
  status: number
}

function formatRetryAfter(seconds: number | null): string {
  if (!seconds || seconds <= 0) {
    return "Please wait a few seconds and try again."
  }
  return seconds === 1 ? "Try again in 1 second." : `Try again in ${seconds} seconds.`
}

function parseApiError(status: number, rawText: string): string {
  const fallback = `API Error: ${status}`
  let parsed: unknown = null

  try {
    parsed = JSON.parse(rawText)
  } catch {
    parsed = null
  }

  const detail = parsed && typeof parsed === "object" && "detail" in parsed ? (parsed as { detail?: unknown }).detail : null

  if (status === 429) {
    if (detail && typeof detail === "object") {
      const retryAfter = Number((detail as { retry_after?: unknown }).retry_after)
      const baseMessage = typeof (detail as { error?: unknown }).error === "string"
        ? String((detail as { error?: unknown }).error)
        : "Too many requests right now."
      return `${baseMessage} ${formatRetryAfter(Number.isFinite(retryAfter) ? retryAfter : null)}`
    }
    return `Too many requests right now. ${formatRetryAfter(null)}`
  }

  if (detail && typeof detail === "string") {
    return detail
  }

  if (detail && typeof detail === "object" && typeof (detail as { error?: unknown }).error === "string") {
    return String((detail as { error?: unknown }).error)
  }

  if (rawText.trim()) {
    return `${fallback} - ${rawText}`
  }
  return fallback
}

export async function fetchJSON<T>(
  path: string,
  params?: Record<string, string | number | boolean>,
  options?: FetchOptions
): Promise<ApiResponse<T>> {
  let url = `${API_BASE_URL}${path}`
  const method = options?.method || 'GET'

  if (params && method !== 'POST') {
    const searchParams = new URLSearchParams()
    Object.entries(params).forEach(([key, value]) => {
      if (value !== null && value !== undefined) {
        searchParams.append(key, String(value))
      }
    })
    const queryString = searchParams.toString()
    if (queryString) {
      url += `?${queryString}`
    }
  }

  const token = getToken()
  const isCacheableGet = method === 'GET'
  const requestKey = isCacheableGet ? `${method}:${url}:${token ?? 'anonymous'}` : null

  if (!isCacheableGet) {
    recentGetResponses.clear()
  }

  if (requestKey) {
    const cached = recentGetResponses.get(requestKey)
    if (cached && cached.expiresAt > Date.now()) {
      return cached.response as ApiResponse<T>
    }
    recentGetResponses.delete(requestKey)

    const inflight = inflightGetRequests.get(requestKey)
    if (inflight) {
      return inflight as Promise<ApiResponse<T>>
    }
  }

  const performRequest = async (): Promise<ApiResponse<T>> => {
    const timeoutMs = options?.timeoutMs ?? 30_000
    const controller = new AbortController()
    const abortFromCaller = () => controller.abort()
    const timeoutId = setTimeout(() => controller.abort(), timeoutMs)
    options?.signal?.addEventListener('abort', abortFromCaller, { once: true })

    try {
      // Build headers with Authorization if token exists
      const headers: Record<string, string> = {
        'Content-Type': 'application/json',
        ...options?.headers,
      }

      if (token) {
        headers['Authorization'] = `Bearer ${token}`
      }

      const response = await fetch(url, {
        method,
        headers,
        body: options?.body ? JSON.stringify(options.body) : undefined,
        signal: controller.signal,
      })

      if (!response.ok) {
        // Auto-logout on 401 Unauthorized
        if (response.status === 401 && options?.autoLogoutOn401 !== false) {
          logout()
          if (typeof window !== 'undefined') {
            window.location.href = '/login'
          }
          return {
            data: null,
            error: 'Session expired. Please log in again.',
            status: 401,
          }
        }

        const errorText = await response.text()
        return {
          data: null,
          error: parseApiError(response.status, errorText),
          status: response.status,
        }
      }

      const data = await response.json()
      return {
        data: data as T,
        error: null,
        status: response.status,
      }
    } catch (error) {
      if (error instanceof Error && error.name === 'AbortError') {
        return {
          data: null,
          error: `Request timeout after ${timeoutMs}ms`,
          status: 0,
        }
      }
      const errorMessage = error instanceof Error ? error.message : 'Unknown error'
      return {
        data: null,
        error: `Network error: ${errorMessage}`,
        status: 0,
      }
    } finally {
      clearTimeout(timeoutId)
      options?.signal?.removeEventListener('abort', abortFromCaller)
    }
  }

  const requestPromise = performRequest()

  if (!requestKey) {
    return requestPromise
  }

  inflightGetRequests.set(requestKey, requestPromise as Promise<ApiResponse<unknown>>)
  try {
    const response = await requestPromise
    if (!response.error) {
      recentGetResponses.set(requestKey, {
        expiresAt: Date.now() + GET_RESPONSE_CACHE_TTL_MS,
        response: response as ApiResponse<unknown>,
      })
    }
    return response
  } finally {
    inflightGetRequests.delete(requestKey)
  }
}
