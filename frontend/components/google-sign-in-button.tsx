"use client"

import { useEffect, useRef, useState } from "react"

import type { MarketingLocale } from "@/lib/marketing-locale"

declare global {
  interface Window {
    google?: {
      accounts?: {
        id?: {
          initialize: (options: {
            client_id: string
            callback: (response: { credential?: string }) => void
          }) => void
          renderButton: (
            parent: HTMLElement,
            options: {
              theme?: "outline" | "filled_blue" | "filled_black"
              size?: "large" | "medium" | "small"
              width?: number
              text?: "continue_with" | "signin_with" | "signup_with"
              shape?: "rectangular" | "pill" | "circle" | "square"
              locale?: string
            }
          ) => void
        }
      }
    }
  }
}

type GoogleSignInButtonProps = {
  locale: MarketingLocale
  mode: "signin" | "signup"
  onCredential: (idToken: string) => void | Promise<void>
}

const GIS_SCRIPT_ID = "google-identity-services"

export function GoogleSignInButton({ locale, mode, onCredential }: GoogleSignInButtonProps) {
  const wrapperRef = useRef<HTMLDivElement | null>(null)
  const containerRef = useRef<HTMLDivElement | null>(null)
  const [isReady, setIsReady] = useState(false)
  const [buttonWidth, setButtonWidth] = useState(360)
  const clientId = process.env.NEXT_PUBLIC_GOOGLE_OAUTH_CLIENT_ID

  useEffect(() => {
    if (typeof window === "undefined" || !wrapperRef.current) {
      return
    }

    const updateWidth = () => {
      const nextWidth = Math.max(240, Math.min(400, Math.floor(wrapperRef.current?.clientWidth ?? 360)))
      setButtonWidth(nextWidth)
    }

    updateWidth()

    if (typeof ResizeObserver === "undefined") {
      window.addEventListener("resize", updateWidth)
      return () => window.removeEventListener("resize", updateWidth)
    }

    const observer = new ResizeObserver(() => updateWidth())
    observer.observe(wrapperRef.current)
    return () => observer.disconnect()
  }, [])

  useEffect(() => {
    if (!clientId || typeof window === "undefined") {
      return
    }

    const initialize = () => {
      if (!window.google?.accounts?.id || !containerRef.current) {
        return
      }
      containerRef.current.innerHTML = ""
      window.google.accounts.id.initialize({
        client_id: clientId,
        callback: ({ credential }) => {
          if (credential) {
            void onCredential(credential)
          }
        },
      })
      window.google.accounts.id.renderButton(containerRef.current, {
        theme: "outline",
        size: "large",
        width: buttonWidth,
        shape: "rectangular",
        text: mode === "signup" ? "signup_with" : "signin_with",
        locale,
      })
      setIsReady(true)
    }

    const existingScript = document.getElementById(GIS_SCRIPT_ID) as HTMLScriptElement | null
    if (existingScript) {
      if (window.google?.accounts?.id) {
        initialize()
      } else {
        existingScript.addEventListener("load", initialize, { once: true })
      }
      return
    }

    const script = document.createElement("script")
    script.id = GIS_SCRIPT_ID
    script.src = "https://accounts.google.com/gsi/client"
    script.async = true
    script.defer = true
    script.onload = initialize
    document.head.appendChild(script)

    return () => {
      script.onload = null
    }
  }, [buttonWidth, clientId, locale, mode, onCredential])

  if (!clientId) {
    return null
  }

  return (
    <div className="rounded-[var(--r-3)] border border-[var(--hair-2)] bg-[var(--s-raised)] p-3 text-[var(--ink-1)] shadow-[0_8px_24px_-18px_rgb(0_0_0/0.9)] transition-colors duration-[var(--t-hover)] ease-[var(--e-out-quart)] hover:bg-[var(--s-raised-hi)]">
      <div ref={wrapperRef} className="relative flex min-h-11 items-center justify-center">
        <div ref={containerRef} className="flex w-full justify-center" />
        {!isReady ? <div className="h-11 w-full rounded-[var(--r-2)] border border-[var(--hair)] bg-[rgb(var(--c-fg)/0.05)] animate-pulse" /> : null}
      </div>
    </div>
  )
}
