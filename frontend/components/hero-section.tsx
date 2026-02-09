"use client"

import Link from "next/link"
import { Button } from "@/components/ui/button"
import { ArrowRight, Search } from "lucide-react"
import { StatBanner } from "@/components/stat-banner"

export function HeroSection() {
  return (
    <section className="relative pt-32 pb-12 lg:pt-44 lg:pb-16 overflow-hidden">
      {/* Multi-layer gradient background like AlliAI */}
      <div className="absolute inset-0">
        {/* Base gradient - lavender to cream */}
        <div className="absolute inset-0 bg-linear-to-br from-indigo-50/90 via-background to-amber-50/70" />
        {/* Accent blob left */}
        <div className="absolute -top-24 -left-24 w-96 h-96 bg-indigo-100/50 rounded-full blur-3xl" />
        {/* Accent blob right */}
        <div className="absolute top-1/2 -right-24 w-80 h-80 bg-amber-100/60 rounded-full blur-3xl" />
      </div>
      
      {/* Decorative wave pattern */}
      <div className="absolute bottom-0 left-0 right-0 h-40 opacity-20">
        <svg className="w-full h-full" viewBox="0 0 1440 160" fill="none" xmlns="http://www.w3.org/2000/svg" preserveAspectRatio="none">
          <path d="M0 80C180 40 360 120 540 80C720 40 900 120 1080 80C1260 40 1350 100 1440 80V160H0V80Z" fill="currentColor" className="text-border" />
          <path d="M0 100C240 60 480 140 720 100C960 60 1200 140 1440 100V160H0V100Z" fill="currentColor" className="text-muted/30" />
        </svg>
      </div>
      
      <div className="relative max-w-5xl mx-auto px-6 lg:px-8">
        <div className="text-center">
          {/* Eyebrow - concise tagline with subtle pill background */}
          <div className="inline-flex items-center gap-2.5 text-foreground text-base font-medium mb-10 bg-primary/10 px-5 py-2.5 rounded-full">
            <Search className="w-4 h-4 text-primary" />
            <span>SEO + GEO Automation</span>
          </div>
          
          {/* H1 - Single dominant business benefit */}
          <h1 className="text-5xl sm:text-6xl lg:text-[4.25rem] xl:text-[4.75rem] font-bold text-foreground leading-[1.08] tracking-tight mb-6">
            AI-first SEO + GEO automation for the{" "}
            <span className="bg-amber-200/80 px-4 py-1 rounded-xl inline-block">new search era</span>.
          </h1>
          
          {/* Subtitle - action & ROI oriented */}
          <p className="text-xl sm:text-2xl text-primary font-medium mb-10">
            Scale technical SEO, increase GEO visibility, and turn insights into high-impact actions—fast.
          </p>
          
          {/* Product flow */}
          <div className="flex flex-wrap items-center justify-center gap-2 text-sm text-muted-foreground mb-12">
            <span className="bg-card border border-border px-3 py-1.5 rounded-full">Crawl</span>
            <ArrowRight className="w-3 h-3 text-muted-foreground/50" />
            <span className="bg-card border border-border px-3 py-1.5 rounded-full">Detect issues</span>
            <ArrowRight className="w-3 h-3 text-muted-foreground/50" />
            <span className="bg-card border border-border px-3 py-1.5 rounded-full">Score by impact</span>
            <ArrowRight className="w-3 h-3 text-muted-foreground/50" />
            <span className="bg-card border border-border px-3 py-1.5 rounded-full">Propose actions</span>
            <ArrowRight className="w-3 h-3 text-muted-foreground/50" />
            <span className="bg-card border border-border px-3 py-1.5 rounded-full">Approval queue</span>
            <ArrowRight className="w-3 h-3 text-muted-foreground/50" />
            <span className="bg-card border border-border px-3 py-1.5 rounded-full">Apply or export</span>
          </div>
          
          {/* CTAs */}
          <div className="flex flex-col sm:flex-row items-center justify-center gap-4 mb-16">
            <Button size="lg" className="text-base px-8 h-14 font-semibold rounded-xl shadow-sm" asChild>
              <Link href="/signup">
                Start Free Audit
                <ArrowRight className="w-4 h-4 ml-2" />
              </Link>
            </Button>
            <Button
              variant="outline"
              size="lg"
              className="text-base px-8 h-14 font-semibold rounded-xl bg-card border-2 hover:bg-muted"
              asChild
            >
              <Link href="/login">
                Request a Demo
              </Link>
            </Button>
          </div>
        </div>
      </div>
      
      {/* Striking stat banner below hero */}
      <StatBanner />
    </section>
  )
}
