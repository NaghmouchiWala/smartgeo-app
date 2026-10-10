"use client"

import Link from "next/link"
import { useEffect, useState } from "react"
import { useRouter } from "next/navigation"
import { Menu, X } from "lucide-react"
import { getUser, hasProject, isAuthenticated, logout } from "@/lib/auth"
import { BrandLogo } from "@/components/brand-logo"
import { Reveal } from "@/components/reveal"
import { getMarketingCopy } from "@/lib/marketing-copy"
import { buildLocaleHref, getLocalizedPath, getMarketingHomePath, type MarketingLocale } from "@/lib/marketing-locale"
import { cn } from "@/lib/utils"

type HeaderAuthState = "guest" | "authed_with_project" | "authed_no_project"

type HeaderProps = {
  locale: MarketingLocale
}

const QUIET_ACTION =
  "inline-flex items-center justify-center rounded-full text-sm font-medium text-ink-3 transition-colors duration-[240ms] [transition-timing-function:var(--e-out-quart)] hover:text-ink-1"

export function Header({ locale }: HeaderProps) {
  const router = useRouter()
  const [mobileMenuOpen, setMobileMenuOpen] = useState(false)
  const [scrolled, setScrolled] = useState(false)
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

  const navItems = [
    { href: "#how-it-works", label: copy.header.nav.howItWorks },
    { href: "#features", label: copy.header.nav.features },
    { href: "#integrations", label: copy.header.nav.integrations },
    { href: "#pricing", label: copy.header.nav.pricing },
    { href: "#faq", label: copy.header.nav.faq },
  ]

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
    const syncScrolled = () => setScrolled(window.scrollY > 8)

    syncScrolled()
    window.addEventListener("scroll", syncScrolled, { passive: true })
    return () => {
      window.removeEventListener("scroll", syncScrolled)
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
          <Link href="/dashboard" className="btn-ghost btn-compact">
            {copy.header.auth.dashboard}
          </Link>
          <button type="button" onClick={handleLogout} className={QUIET_ACTION}>
            {copy.header.auth.logout}
          </button>
        </>
      )
    }

    if (authState === "authed_no_project") {
      return (
        <>
          <span className="hidden text-sm text-ink-3 lg:inline">
            {copy.header.auth.hi} {userName}
          </span>
          <Link href={onboardingPath} className="btn-ghost btn-compact">
            {copy.header.auth.completeSetup}
          </Link>
          <button type="button" onClick={handleLogout} className={QUIET_ACTION}>
            {copy.header.auth.logout}
          </button>
        </>
      )
    }

    return (
      <>
        <Link href={loginPath} className="btn-ghost btn-compact">
          {copy.header.auth.signIn}
        </Link>
        <Link href={signupPath} className="btn-solid btn-compact">
          {copy.header.auth.startFreeTrial}
        </Link>
      </>
    )
  }

  const renderMobileAuthActions = () => {
    if (authState === "authed_with_project") {
      return (
        <>
          <Link href="/dashboard" onClick={closeMobileMenu} className="btn-ghost btn-compact w-full">
            {copy.header.auth.dashboard}
          </Link>
          <button type="button" onClick={handleLogout} className={cn(QUIET_ACTION, "w-full py-2")}>
            {copy.header.auth.logout}
          </button>
        </>
      )
    }

    if (authState === "authed_no_project") {
      return (
        <>
          <Link href={onboardingPath} onClick={closeMobileMenu} className="btn-ghost btn-compact w-full">
            {copy.header.auth.completeSetup}
          </Link>
          <button type="button" onClick={handleLogout} className={cn(QUIET_ACTION, "w-full py-2")}>
            {copy.header.auth.logout}
          </button>
        </>
      )
    }

    return (
      <>
        <Link href={loginPath} onClick={closeMobileMenu} className="btn-ghost btn-compact w-full">
          {copy.header.auth.signIn}
        </Link>
        <Link href={signupPath} onClick={closeMobileMenu} className="btn-solid btn-compact w-full">
          {copy.header.auth.startFreeTrial}
        </Link>
      </>
    )
  }

  const renderMobileQuickAction = () => {
    if (authState === "guest") {
      return (
        <Link href={signupPath} className="btn-solid btn-compact">
          {copy.header.auth.startFree}
        </Link>
      )
    }

    if (authState === "authed_with_project") {
      return (
        <Link href="/dashboard" className="btn-ghost btn-compact">
          {copy.header.auth.dashboard}
        </Link>
      )
    }

    return (
      <Link href={onboardingPath} className="btn-ghost btn-compact">
        {copy.header.auth.setup}
      </Link>
    )
  }

  const localeLinkClass = (isActive: boolean) =>
    cn(
      "rounded-full px-2.5 py-1 text-xs font-semibold tracking-[0.08em] transition-colors duration-[240ms] [transition-timing-function:var(--e-out-quart)]",
      isActive
        ? "bg-chrome text-[var(--chrome-ink)]"
        : "text-ink-3 hover:bg-[rgb(var(--c-fg)/0.06)] hover:text-ink-1",
    )

  return (
    <header
      className={cn(
        "fixed top-0 right-0 left-0 z-50 border-b transition-[background-color,border-color,backdrop-filter] duration-[240ms] [transition-timing-function:var(--e-out-quart)]",
        scrolled || mobileMenuOpen
          ? "border-hair bg-[rgb(var(--c-body)/0.72)] backdrop-blur-xl"
          : "border-transparent bg-transparent",
      )}
    >
      <div className="mx-auto max-w-7xl px-4 sm:px-6 lg:px-8">
        <div className="flex h-16 items-center justify-between md:h-20">
          <Link href={homePath} className="flex items-center gap-2" aria-label="SmartGEO">
            <BrandLogo iconClassName="h-14 w-[170px]" />
          </Link>

          <nav className="hidden items-center gap-9 md:flex">
            {navItems.map((item) => (
              <Link key={item.href} href={item.href} className="nav-link text-sm font-medium">
                {item.label}
              </Link>
            ))}
          </nav>

          <div className="hidden items-center gap-3 md:flex">
            <div className="flex items-center gap-1 rounded-full border border-hair p-1">
              <Link href={switchToEnHref} className={localeLinkClass(locale === "en")}>
                EN
              </Link>
              <Link href={switchToFrHref} className={localeLinkClass(locale === "fr")}>
                FR
              </Link>
            </div>
            <span aria-hidden="true" className="h-5 w-px bg-[var(--hair)]" />
            {renderDesktopAuthActions()}
          </div>

          <div className="flex items-center gap-2 md:hidden">
            {renderMobileQuickAction()}
            <button
              type="button"
              className="inline-flex h-10 w-10 items-center justify-center rounded-full border border-hair text-ink-2 transition-colors duration-[240ms] [transition-timing-function:var(--e-out-quart)] hover:border-hair-2 hover:text-ink-1"
              onClick={() => setMobileMenuOpen(!mobileMenuOpen)}
              aria-label="Toggle menu"
              aria-expanded={mobileMenuOpen}
            >
              {mobileMenuOpen ? <X className="h-5 w-5" /> : <Menu className="h-5 w-5" />}
            </button>
          </div>
        </div>
      </div>

      {mobileMenuOpen && (
        <div className="border-t border-hair bg-[rgb(var(--c-body)/0.97)] backdrop-blur-xl md:hidden">
          <div className="mx-auto max-w-7xl px-4 pb-8 sm:px-6">
            <nav className="flex flex-col">
              <Reveal index={0} className="flex items-center gap-1 self-start rounded-full border border-hair p-1 my-5">
                <Link href={switchToEnHref} className={localeLinkClass(locale === "en")}>
                  EN
                </Link>
                <Link href={switchToFrHref} className={localeLinkClass(locale === "fr")}>
                  FR
                </Link>
              </Reveal>

              {navItems.map((item, itemIndex) => (
                <Reveal key={item.href} index={itemIndex + 1} className="border-t border-hair">
                  <Link
                    href={item.href}
                    onClick={closeMobileMenu}
                    className="group flex items-center justify-between py-4 text-[0.9375rem] font-medium text-ink-2 transition-colors duration-[240ms] [transition-timing-function:var(--e-out-quart)] hover:text-ink-1"
                  >
                    {item.label}
                    <span aria-hidden="true" className="h-1 w-1 rounded-full bg-chrome opacity-0 transition-opacity duration-[240ms] group-hover:opacity-100" />
                  </Link>
                </Reveal>
              ))}

              <Reveal index={navItems.length + 1} className="flex flex-col gap-3 border-t border-hair pt-6">
                {renderMobileAuthActions()}
              </Reveal>
            </nav>
          </div>
        </div>
      )}
    </header>
  )
}
