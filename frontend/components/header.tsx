"use client"

import Link from "next/link"
import { useEffect, useState } from "react"
import { useRouter } from "next/navigation"
import { Menu, X } from "lucide-react"
import { Button } from "@/components/ui/button"
import { getUser, hasProject, isAuthenticated, logout } from "@/lib/auth"
import { BrandLogo } from "@/components/brand-logo"
import { getMarketingCopy } from "@/lib/marketing-copy"
import { buildLocaleHref, getLocalizedPath, getMarketingHomePath, type MarketingLocale } from "@/lib/marketing-locale"

type HeaderAuthState = "guest" | "authed_with_project" | "authed_no_project"

type HeaderProps = {
  locale: MarketingLocale
}

export function Header({ locale }: HeaderProps) {
  const router = useRouter()
  const [mobileMenuOpen, setMobileMenuOpen] = useState(false)
  const [authState, setAuthState] = useState<HeaderAuthState>("guest")
  const [userName, setUserName] = useState("")
  const [currentPathname, setCurrentPathname] = useState(getMarketingHomePath(locale))
  const [currentSearch, setCurrentSearch] = useState("")
  const [hash, setHash] = useState("")
  const copy = getMarketingCopy(locale)
  const homePath = getMarketingHomePath(locale)
  const loginPath = getLocalizedPath(locale, "/login")
  const signupPath = getLocalizedPath(locale, "/signup")
  const onboardingPath = getLocalizedPath(locale, "/onboarding")
  const switchToEnHref = buildLocaleHref("en", currentPathname, currentSearch, hash)
  const switchToFrHref = buildLocaleHref("fr", currentPathname, currentSearch, hash)

  useEffect(() => {
    const syncLocation = () => {
      setCurrentPathname(window.location.pathname || "/")
      setCurrentSearch(window.location.search || "")
      setHash(window.location.hash)
    }

    syncLocation()
    window.addEventListener("popstate", syncLocation)
    window.addEventListener("hashchange", syncLocation)
    return () => {
      window.removeEventListener("popstate", syncLocation)
      window.removeEventListener("hashchange", syncLocation)
    }
  }, [])

  useEffect(() => {
    const syncAuthState = () => {
      if (!isAuthenticated()) {
        setAuthState("guest")
        setUserName("")
        return
      }

      const currentUser = getUser()
      setUserName(currentUser?.name ?? copy.header.auth.account)
      setAuthState(hasProject() ? "authed_with_project" : "authed_no_project")
    }

    syncAuthState()
    window.addEventListener("storage", syncAuthState)
    window.addEventListener("focus", syncAuthState)

    return () => {
      window.removeEventListener("storage", syncAuthState)
      window.removeEventListener("focus", syncAuthState)
    }
  }, [copy.header.auth.account])

  const handleLogout = () => {
    logout()
    setMobileMenuOpen(false)
    router.push(loginPath)
  }

  const closeMobileMenu = () => setMobileMenuOpen(false)

  const renderDesktopAuthActions = () => {
    if (authState === "authed_with_project") {
      return (
        <>
          <Button variant="ghost" size="sm" asChild>
            <Link href="/dashboard">{copy.header.auth.dashboard}</Link>
          </Button>
          <Button variant="outline" size="sm" onClick={handleLogout}>
            {copy.header.auth.logout}
          </Button>
        </>
      )
    }

    if (authState === "authed_no_project") {
      return (
        <>
          <span className="text-sm text-muted-foreground hidden lg:inline">{copy.header.auth.hi} {userName}</span>
          <Button variant="ghost" size="sm" asChild>
            <Link href={onboardingPath}>{copy.header.auth.completeSetup}</Link>
          </Button>
          <Button variant="outline" size="sm" onClick={handleLogout}>
            {copy.header.auth.logout}
          </Button>
        </>
      )
    }

    return (
      <>
        <Button variant="ghost" size="sm" asChild>
          <Link href={loginPath}>{copy.header.auth.signIn}</Link>
        </Button>
        <Button size="sm" asChild>
          <Link href={signupPath}>{copy.header.auth.startFreeTrial}</Link>
        </Button>
      </>
    )
  }

  const renderMobileAuthActions = () => {
    if (authState === "authed_with_project") {
      return (
        <>
          <Button variant="ghost" size="sm" className="justify-start" asChild>
            <Link href="/dashboard" onClick={closeMobileMenu}>
              {copy.header.auth.dashboard}
            </Link>
          </Button>
          <Button variant="outline" size="sm" className="justify-start" onClick={handleLogout}>
            {copy.header.auth.logout}
          </Button>
        </>
      )
    }

    if (authState === "authed_no_project") {
      return (
        <>
          <Button variant="ghost" size="sm" className="justify-start" asChild>
            <Link href={onboardingPath} onClick={closeMobileMenu}>
              {copy.header.auth.completeSetup}
            </Link>
          </Button>
          <Button variant="outline" size="sm" className="justify-start" onClick={handleLogout}>
            {copy.header.auth.logout}
          </Button>
        </>
      )
    }

    return (
      <>
        <Button variant="ghost" size="sm" className="justify-start" asChild>
            <Link href={loginPath} onClick={closeMobileMenu}>
            {copy.header.auth.signIn}
          </Link>
        </Button>
        <Button size="sm" asChild>
            <Link href={signupPath} onClick={closeMobileMenu}>
            {copy.header.auth.startFreeTrial}
          </Link>
        </Button>
      </>
    )
  }

  const renderMobileQuickAction = () => {
    if (authState === "guest") {
      return (
        <Button size="sm" asChild>
          <Link href={signupPath}>{copy.header.auth.startFree}</Link>
        </Button>
      )
    }

    if (authState === "authed_with_project") {
      return (
        <Button variant="outline" size="sm" asChild>
          <Link href="/dashboard">{copy.header.auth.dashboard}</Link>
        </Button>
      )
    }

    return (
      <Button variant="outline" size="sm" asChild>
        <Link href={onboardingPath}>{copy.header.auth.setup}</Link>
      </Button>
    )
  }

  return (
    <header className="fixed top-0 left-0 right-0 z-50 bg-background/80 backdrop-blur-md border-b border-border">
      <div className="max-w-7xl mx-auto px-4 sm:px-6 lg:px-8">
        <div className="flex items-center justify-between h-16">
          <Link href={homePath} className="flex items-center gap-2">
            <BrandLogo iconClassName="h-14 w-[170px]" />
          </Link>

          <nav className="hidden md:flex items-center gap-8">
            <Link href="#how-it-works" className="text-muted-foreground hover:text-foreground transition-colors text-sm">
              {copy.header.nav.howItWorks}
            </Link>
            <Link href="#features" className="text-muted-foreground hover:text-foreground transition-colors text-sm">
              {copy.header.nav.features}
            </Link>
            <Link href="#integrations" className="text-muted-foreground hover:text-foreground transition-colors text-sm">
              {copy.header.nav.integrations}
            </Link>
            <Link href="#pricing" className="text-muted-foreground hover:text-foreground transition-colors text-sm">
              {copy.header.nav.pricing}
            </Link>
            <Link href="#faq" className="text-muted-foreground hover:text-foreground transition-colors text-sm">
              {copy.header.nav.faq}
            </Link>
          </nav>

          <div className="hidden md:flex items-center gap-4">
            <div className="flex items-center border border-border rounded-lg overflow-hidden text-sm">
              <Link
                href={switchToEnHref}
                className={`px-2.5 py-1.5 font-medium ${locale === "en" ? "bg-primary text-primary-foreground" : "text-muted-foreground hover:bg-muted"}`}
              >
                EN
              </Link>
              <Link
                href={switchToFrHref}
                className={`px-2.5 py-1.5 font-medium ${locale === "fr" ? "bg-primary text-primary-foreground" : "text-muted-foreground hover:bg-muted"}`}
              >
                FR
              </Link>
            </div>
            {renderDesktopAuthActions()}
          </div>

          <div className="md:hidden flex items-center gap-2">
            {renderMobileQuickAction()}
            <button
              className="p-2"
              onClick={() => setMobileMenuOpen(!mobileMenuOpen)}
              aria-label="Toggle menu"
            >
              {mobileMenuOpen ? <X className="w-5 h-5" /> : <Menu className="w-5 h-5" />}
            </button>
          </div>
        </div>

        {mobileMenuOpen && (
          <div className="md:hidden py-4 border-t border-border">
            <nav className="flex flex-col gap-4">
              <div className="flex items-center gap-2 pb-2">
                <Link href={switchToEnHref} className={`px-3 py-1.5 rounded-md text-sm ${locale === "en" ? "bg-primary text-primary-foreground" : "bg-muted text-muted-foreground"}`}>EN</Link>
                <Link href={switchToFrHref} className={`px-3 py-1.5 rounded-md text-sm ${locale === "fr" ? "bg-primary text-primary-foreground" : "bg-muted text-muted-foreground"}`}>FR</Link>
              </div>
              <Link href="#how-it-works" className="text-muted-foreground hover:text-foreground transition-colors text-sm">
                {copy.header.nav.howItWorks}
              </Link>
              <Link href="#features" className="text-muted-foreground hover:text-foreground transition-colors text-sm">
                {copy.header.nav.features}
              </Link>
              <Link href="#integrations" className="text-muted-foreground hover:text-foreground transition-colors text-sm">
                {copy.header.nav.integrations}
              </Link>
              <Link href="#pricing" className="text-muted-foreground hover:text-foreground transition-colors text-sm">
                {copy.header.nav.pricing}
              </Link>
              <Link href="#faq" className="text-muted-foreground hover:text-foreground transition-colors text-sm">
                {copy.header.nav.faq}
              </Link>
              <div className="flex flex-col gap-2 pt-4 border-t border-border">
                {renderMobileAuthActions()}
              </div>
            </nav>
          </div>
        )}
      </div>
    </header>
  )
}
