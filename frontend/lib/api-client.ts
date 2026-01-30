import { getToken } from './auth'

const API_BASE_URL = process.env.NEXT_PUBLIC_API_BASE_URL || 'http://127.0.0.1:8000'

export interface FetchOptions {
  method?: 'GET' | 'POST' | 'PUT' | 'DELETE'
  headers?: Record<string, string>
  body?: unknown
}

export interface ApiResponse<T> {
  data: T | null
  error: string | null
  status: number
}

export async function fetchJSON<T>(
  path: string,
  params?: Record<string, string | number | boolean>,
  options?: FetchOptions
): Promise<ApiResponse<T>> {
  try {
    let url = `${API_BASE_URL}${path}`

    if (params && options?.method !== 'POST') {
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

    // Build headers with Authorization if token exists
    const headers: Record<string, string> = {
      'Content-Type': 'application/json',
      ...options?.headers,
    }

    const token = getToken()
    if (token) {
      headers['Authorization'] = `Bearer ${token}`
    }

    const response = await fetch(url, {
      method: options?.method || 'GET',
      headers,
      body: options?.body ? JSON.stringify(options.body) : undefined,
    })

    if (!response.ok) {
      const errorText = await response.text()
      return {
        data: null,
        error: `API Error: ${response.status} - ${errorText}`,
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
    const errorMessage = error instanceof Error ? error.message : 'Unknown error'
    return {
      data: null,
      error: `Network error: ${errorMessage}`,
      status: 0,
    }
  }
}
