"use client"

import Link from "next/link"
import { useState } from "react"
import { Menu, X } from "lucide-react"
import { Button } from "@/components/ui/button"

export function Header() {
  const [mobileMenuOpen, setMobileMenuOpen] = useState(false)

  return (
    <header className="fixed top-0 left-0 right-0 z-50 bg-background/80 backdrop-blur-md border-b border-border">
      <div className="max-w-7xl mx-auto px-4 sm:px-6 lg:px-8">
        <div className="flex items-center justify-between h-16">
          <Link href="/" className="flex items-center gap-2">
            <div className="w-8 h-8 bg-primary rounded-lg flex items-center justify-center">
              <span className="text-primary-foreground font-bold text-base">1</span>
            </div>
            <span className="font-semibold text-foreground text-lg">Click SEO</span>
          </Link>

          <nav className="hidden md:flex items-center gap-8">
            <Link href="#how-it-works" className="text-muted-foreground hover:text-foreground transition-colors text-sm">
              How it works
            </Link>
            <Link href="#features" className="text-muted-foreground hover:text-foreground transition-colors text-sm">
              Features
            </Link>
            <Link href="#integrations" className="text-muted-foreground hover:text-foreground transition-colors text-sm">
              Integrations
            </Link>
            <Link href="#pricing" className="text-muted-foreground hover:text-foreground transition-colors text-sm">
              Pricing
            </Link>
            <Link href="#faq" className="text-muted-foreground hover:text-foreground transition-colors text-sm">
              FAQ
            </Link>
          </nav>

          <div className="hidden md:flex items-center gap-4">
            {/* Language selector */}
            <div className="flex items-center border border-border rounded-lg overflow-hidden text-sm">
              <button type="button" className="px-2.5 py-1.5 bg-primary text-primary-foreground font-medium">
                EN
              </button>
              <button type="button" className="px-2.5 py-1.5 text-muted-foreground hover:text-foreground transition-colors">
                FR
              </button>
            </div>
            <Button variant="ghost" size="sm" asChild>
              <Link href="/login">Sign In</Link>
            </Button>
            <Button size="sm" asChild>
              <Link href="/login">Start Free Trial</Link>
            </Button>
          </div>

          <button
            className="md:hidden p-2"
            onClick={() => setMobileMenuOpen(!mobileMenuOpen)}
            aria-label="Toggle menu"
          >
            {mobileMenuOpen ? <X className="w-5 h-5" /> : <Menu className="w-5 h-5" />}
          </button>
        </div>

        {mobileMenuOpen && (
          <div className="md:hidden py-4 border-t border-border">
            <nav className="flex flex-col gap-4">
              <Link href="#how-it-works" className="text-muted-foreground hover:text-foreground transition-colors text-sm">
                How it works
              </Link>
              <Link href="#features" className="text-muted-foreground hover:text-foreground transition-colors text-sm">
                Features
              </Link>
              <Link href="#integrations" className="text-muted-foreground hover:text-foreground transition-colors text-sm">
                Integrations
              </Link>
              <Link href="#pricing" className="text-muted-foreground hover:text-foreground transition-colors text-sm">
                Pricing
              </Link>
              <Link href="#faq" className="text-muted-foreground hover:text-foreground transition-colors text-sm">
                FAQ
              </Link>
              <div className="flex flex-col gap-2 pt-4 border-t border-border">
                <Button variant="ghost" size="sm" className="justify-start" asChild>
                  <Link href="/login">Sign In</Link>
                </Button>
                <Button size="sm" asChild>
                  <Link href="/login">Start Free Trial</Link>
                </Button>
              </div>
            </nav>
          </div>
        )}
      </div>
    </header>
  )
}
