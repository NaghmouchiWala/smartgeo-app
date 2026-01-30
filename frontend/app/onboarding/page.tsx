"use client"

import React from "react"

import { useState, useEffect } from "react"
import { useRouter } from "next/navigation"
import Link from "next/link"
import { Button } from "@/components/ui/button"
import { Input } from "@/components/ui/input"
import { Label } from "@/components/ui/label"
import { Card, CardContent, CardDescription, CardHeader, CardTitle } from "@/components/ui/card"
import { fetchJSON } from "@/lib/api-client"
import { getUser, setProjectId, isAuthenticated, logout, getProjectId } from "@/lib/auth"
import { ArrowRight, Globe } from "lucide-react"

export default function OnboardingPage() {
  const router = useRouter()
  const [projectName, setProjectName] = useState("")
  const [baseUrl, setBaseUrl] = useState("")
  const [isLoading, setIsLoading] = useState(false)
  const [isBootstrapping, setIsBootstrapping] = useState(false)
  const [error, setError] = useState("")
  const [user, setUser] = useState<{ name: string; email: string } | null>(null)
  const [isInitializing, setIsInitializing] = useState(true)

  useEffect(() => {
    // Check if user is authenticated
    if (!isAuthenticated()) {
      router.push("/login")
      return
    }

    // If user already has a project in localStorage, skip onboarding
    if (getProjectId()) {
      router.push("/dashboard")
      return
    }

    // Check if user has projects in database (in case localStorage was cleared)
    const checkExistingProjects = async () => {
      try {
        const response = await fetchJSON("/projects")
        if (!response.error && response.data) {
          const projects = response.data as Array<{ id: string; name: string }>
          if (projects.length > 0) {
            // User already has a project, restore it and go to dashboard
            setProjectId(projects[0].id)
            router.push("/dashboard")
            return
          }
        }
      } catch (err) {
        console.warn("Failed to check existing projects:", err)
      }

      // No existing projects, show onboarding form
      const currentUser = getUser()
      setUser(currentUser)
      setIsInitializing(false)
    }

    checkExistingProjects()
  }, [router])

  const validateUrl = (url: string): boolean => {
    try {
      new URL(url.startsWith("http") ? url : `https://${url}`)
      return true
    } catch {
      return false
    }
  }

  const handleSubmit = async (e: React.FormEvent) => {
    e.preventDefault()
    setError("")

    if (!projectName.trim()) {
      setError("Website name is required")
      return
    }

    if (!baseUrl.trim()) {
      setError("Website URL is required")
      return
    }

    if (!validateUrl(baseUrl)) {
      setError("Please enter a valid URL (e.g., example.com or https://example.com)")
      return
    }

    setIsLoading(true)

    try {
      // Format URL
      let formattedUrl = baseUrl.trim()
      if (!formattedUrl.startsWith("http://") && !formattedUrl.startsWith("https://")) {
        formattedUrl = `https://${formattedUrl}`
      }

      // Call backend to create project
      const response = await fetchJSON("/projects", undefined, {
        method: "POST",
        body: {
          name: projectName.trim(),
          base_url: formattedUrl,
        },
      })

      if (response.error) {
        setError(response.error)
        setIsLoading(false)
        return
      }

      const data = response.data as {
        id: string
        name: string
        base_url: string
      }

      // Store project ID
      setProjectId(data.id)

      // Bootstrap the project (fetch homepage, create initial data)
      setIsBootstrapping(true)
      const bootstrapRes = await fetchJSON(`/projects/${data.id}/bootstrap`, undefined, {
        method: "POST",
      })
      setIsBootstrapping(false)

      if (bootstrapRes.error) {
        // Non-blocking: project is created, bootstrap can be retried later
        console.warn("Bootstrap warning:", bootstrapRes.error)
      }

      // Redirect to dashboard
      router.push("/dashboard")
    } catch (err) {
      setError("Failed to create website. Please try again.")
      setIsLoading(false)
    }
  }

  if (isInitializing) {
    return (
      <div className="min-h-screen bg-gradient-to-br from-primary/5 via-background to-accent/5 flex items-center justify-center px-4 py-12">
        <div className="text-center">
          <div className="animate-spin rounded-full h-12 w-12 border-b-2 border-primary mx-auto mb-4" />
          <p className="text-muted-foreground">Loading...</p>
        </div>
      </div>
    )
  }

  return (
    <div className="min-h-screen bg-gradient-to-br from-primary/5 via-background to-accent/5 flex items-center justify-center px-4 py-12">
      <div className="w-full max-w-md">
        {/* Logo */}
        <div className="flex items-center justify-center mb-8">
          <Link href="/" className="flex items-center gap-2">
            <div className="w-10 h-10 bg-primary rounded-lg flex items-center justify-center">
              <span className="text-primary-foreground font-bold text-lg">SM</span>
            </div>
            <span className="font-semibold text-foreground text-xl">SEO Master</span>
          </Link>
        </div>

        <Card className="border-border/50 shadow-lg">
          <CardHeader className="space-y-2">
            <div className="flex items-center gap-2 mb-2">
              <div className="w-8 h-8 bg-primary/10 rounded-lg flex items-center justify-center">
                <Globe className="w-4 h-4 text-primary" />
              </div>
              <CardTitle className="text-2xl font-bold">Add Your Website</CardTitle>
            </div>
            <CardDescription>
              {user ? `Hi ${user.name}! Let's set up your first website for SEO optimization.` : "Let's get started with your first website"}
            </CardDescription>
          </CardHeader>

          <CardContent>
            <form onSubmit={handleSubmit} className="space-y-4">
              {error && (
                <div className="p-3 bg-destructive/10 text-destructive border border-destructive/20 rounded-lg text-sm">
                  {error}
                </div>
              )}

              <div className="space-y-2">
                <Label htmlFor="projectName" className="text-sm font-medium">
                  Website Name
                </Label>
                <Input
                  id="projectName"
                  type="text"
                  placeholder="My Business"
                  value={projectName}
                  onChange={(e) => setProjectName(e.target.value)}
                  required
                  className="h-10"
                />
                <p className="text-xs text-muted-foreground">What do you call this website?</p>
              </div>

              <div className="space-y-2">
                <Label htmlFor="baseUrl" className="text-sm font-medium">
                  Website URL
                </Label>
                <Input
                  id="baseUrl"
                  type="text"
                  placeholder="example.com"
                  value={baseUrl}
                  onChange={(e) => setBaseUrl(e.target.value)}
                  required
                  className="h-10"
                />
                <p className="text-xs text-muted-foreground">The root domain (e.g., example.com or https://example.com)</p>
              </div>

              <Button
                type="submit"
                className="w-full h-11 font-semibold text-base"
                disabled={isLoading || isBootstrapping}
              >
                {isBootstrapping ? "Analyzing your website..." : isLoading ? "Creating project..." : "Continue"}
                <ArrowRight className="w-4 h-4 ml-2" />
              </Button>
            </form>

            <div className="mt-6 pt-6 border-t border-border text-center text-sm">
              <div className="flex items-center justify-between">
                {user && (
                  <span className="text-muted-foreground text-xs">
                    Signed in as <span className="font-medium text-foreground">{user.email}</span>
                  </span>
                )}
                <button
                  onClick={() => {
                    logout()
                    router.push("/login")
                  }}
                  className="text-xs text-primary hover:text-primary/80 font-medium transition-colors"
                >
                  Sign out
                </button>
              </div>
            </div>
          </CardContent>
        </Card>
      </div>
    </div>
  )
}
