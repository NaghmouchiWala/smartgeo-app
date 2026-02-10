"use client"

import Link from "next/link"
import { Button } from "@/components/ui/button"
import { ArrowRight, Search } from "lucide-react"
import { StatBanner } from "@/components/stat-banner"

export function HeroSection() {
  return (
    <section className="relative overflow-hidden pt-32 pb-12 lg:pt-44 lg:pb-16">
      <div className="absolute inset-0">
        <div className="absolute inset-0 bg-linear-to-br from-indigo-50/90 via-background to-amber-50/70" />
        <div className="absolute -top-24 -left-24 h-96 w-96 rounded-full bg-indigo-100/50 blur-3xl" />
        <div className="absolute top-1/2 -right-24 h-80 w-80 rounded-full bg-amber-100/60 blur-3xl" />
      </div>

      <div className="absolute bottom-0 left-0 right-0 h-40 opacity-20">
        <svg
          className="h-full w-full"
          viewBox="0 0 1440 160"
          fill="none"
          xmlns="http://www.w3.org/2000/svg"
          preserveAspectRatio="none"
        >
          <path
            d="M0 80C180 40 360 120 540 80C720 40 900 120 1080 80C1260 40 1350 100 1440 80V160H0V80Z"
            fill="currentColor"
            className="text-border"
          />
          <path
            d="M0 100C240 60 480 140 720 100C960 60 1200 140 1440 100V160H0V100Z"
            fill="currentColor"
            className="text-muted/30"
          />
        </svg>
      </div>

      <div className="relative mx-auto max-w-5xl px-6 lg:px-8">
        <div className="text-center">
          <div className="mb-10 inline-flex items-center gap-2.5 rounded-full bg-primary/10 px-5 py-2.5 text-base font-medium text-foreground">
            <Search className="h-4 w-4 text-primary" />
            <span>SEO + GEO Automation</span>
          </div>

          <h1 className="mb-6 text-4xl leading-[1.18] font-bold tracking-tight text-foreground sm:text-5xl lg:text-[3.75rem] xl:text-[4.25rem]">
            AI-First SEO & GEO Automation
            <br />
            <span className="mt-3 inline-block rounded-2xl bg-amber-200/80 px-6 py-2">100% powered by AI agents</span>
          </h1>

          <p className="mb-10 text-xl font-medium text-primary sm:text-2xl">
            From SEO rankings to GEO — optimization for generative search visibility.
          </p>

          <div className="mb-12 flex flex-wrap items-center justify-center gap-2 text-sm text-muted-foreground">
            <span className="rounded-full border border-border bg-card px-3 py-1.5">Crawl</span>
            <ArrowRight className="h-3 w-3 text-muted-foreground/50" />
            <span className="rounded-full border border-border bg-card px-3 py-1.5">Detect issues</span>
            <ArrowRight className="h-3 w-3 text-muted-foreground/50" />
            <span className="rounded-full border border-border bg-card px-3 py-1.5">Score by impact</span>
            <ArrowRight className="h-3 w-3 text-muted-foreground/50" />
            <span className="rounded-full border border-border bg-card px-3 py-1.5">Propose actions</span>
            <ArrowRight className="h-3 w-3 text-muted-foreground/50" />
            <span className="rounded-full border border-border bg-card px-3 py-1.5">Approval queue</span>
            <ArrowRight className="h-3 w-3 text-muted-foreground/50" />
            <span className="rounded-full border border-border bg-card px-3 py-1.5">Apply or export</span>
          </div>

          <div className="mb-16 flex flex-col items-center justify-center gap-4 sm:flex-row">
            <Button size="lg" className="h-14 rounded-xl px-8 text-base font-semibold shadow-sm" asChild>
              <Link href="/signup">
                Start Free Audit
                <ArrowRight className="ml-2 h-4 w-4" />
              </Link>
            </Button>
            <Button
              variant="outline"
              size="lg"
              className="h-14 rounded-xl border-2 bg-card px-8 text-base font-semibold hover:bg-muted"
              asChild
            >
              <Link href="/contact?mode=demo">Request a Demo</Link>
            </Button>
          </div>
        </div>
      </div>

      <StatBanner />
    </section>
  )
}
