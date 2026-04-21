// Client-side auth helper
// Stores token, user, and project_id in localStorage

export interface User {
  id: string
  name: string
  email: string
  email_verified: boolean
  auth_provider: string
}

// Token management
export function getToken(): string | null {
  if (typeof window === "undefined") return null
  return localStorage.getItem("seo_token")
}

export function setToken(token: string): void {
  if (typeof window === "undefined") return
  localStorage.setItem("seo_token", token)
}

export function clearToken(): void {
  if (typeof window === "undefined") return
  localStorage.removeItem("seo_token")
}

// User management
export function getUser(): User | null {
  if (typeof window === "undefined") return null
  const userStr = localStorage.getItem("seo_user")
  if (!userStr) return null
  try {
    return JSON.parse(userStr) as User
  } catch {
    return null
  }
}

export function setUser(user: User): void {
  if (typeof window === "undefined") return
  localStorage.setItem("seo_user", JSON.stringify(user))
}

export function clearUser(): void {
  if (typeof window === "undefined") return
  localStorage.removeItem("seo_user")
}

// Project ID management
export function getProjectId(): string | null {
  if (typeof window === "undefined") return null
  return localStorage.getItem("seo_project_id")
}

export function setProjectId(projectId: string): void {
  if (typeof window === "undefined") return
  localStorage.setItem("seo_project_id", projectId)
}

export function clearProjectId(): void {
  if (typeof window === "undefined") return
  localStorage.removeItem("seo_project_id")
}

// Logout - clear everything
export function logout(): void {
  if (typeof window === "undefined") return
  clearToken()
  clearUser()
  clearProjectId()
}

// Check if user is authenticated
export function isAuthenticated(): boolean {
  return !!getToken() && !!getUser()
}

export function isEmailVerified(): boolean {
  const user = getUser()
  return !!user?.email_verified
}

export function isEmailVerificationRequired(): boolean {
  const raw = process.env.NEXT_PUBLIC_AUTH_ENFORCE_EMAIL_VERIFICATION?.trim().toLowerCase()
  if (!raw) return false
  return !["0", "false", "no", "off"].includes(raw)
}

// Check if user has selected a project
export function hasProject(): boolean {
  return !!getProjectId()
}
