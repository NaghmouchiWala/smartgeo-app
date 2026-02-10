"use client"

import Link from "next/link"
import { Button } from "@/components/ui/button"
import { ArrowRight, Sparkles } from "lucide-react"

export function SearchEverywhereSection() {
  return (
    <section className="relative py-16 lg:py-24 px-6 lg:px-8 overflow-hidden">
      <div className="absolute inset-0 bg-linear-to-br from-primary/6 via-background to-accent/5" />
      <div className="absolute top-0 left-0 w-96 h-96 bg-primary/8 rounded-full blur-3xl opacity-50" />
      <div className="absolute bottom-0 right-0 w-80 h-80 bg-accent/6 rounded-full blur-3xl opacity-40" />
      <div className="absolute top-0 left-0 right-0 h-px bg-linear-to-r from-transparent via-primary/20 to-transparent" />

      <div className="relative max-w-6xl mx-auto">
        <div className="grid grid-cols-1 lg:grid-cols-2 gap-12 lg:gap-16 items-center">
          <div className="flex items-center lg:min-h-125">
            <h2 className="text-6xl sm:text-7xl lg:text-7xl font-bold text-foreground leading-[1.05] tracking-tight">
              Search is everywhere
              <br />
              <span className="relative inline-block pt-2">
                now<span className="absolute bottom-1 left-0 w-full h-1.5 bg-primary/40 rounded-full" />
              </span>
            </h2>
          </div>

          <div className="space-y-8">
            <div className="inline-flex items-center gap-2 text-xs font-bold text-primary/90 tracking-widest uppercase bg-primary/8 px-5 py-2.5 rounded-full border border-primary/15">
              <Sparkles className="w-4 h-4" />
              <span>The Shift Is Already Happening</span>
            </div>

            <div className="space-y-6">
              <p className="text-2xl font-bold text-foreground leading-tight">
                Google is no longer the only gatekeeper.
              </p>

              <p className="text-lg leading-relaxed text-foreground/85 font-medium">
                AI assistants, generative search engines, and intelligent platforms are redefining how brands are discovered. This shift requires optimization for both traditional SEO and Generative Engine Optimization (GEO).
              </p>

              <p className="text-lg leading-relaxed text-foreground/80">
                GEO focuses on proxy metrics: answer-first content structure, entity coverage, and citation readiness. These signals improve relevance across AI-assisted discovery—without guaranteeing specific citations.
              </p>

              <p className="text-lg leading-relaxed text-foreground/80">
                This new era demands smarter systems, better signals, and human judgment at the core.
              </p>
            </div>

            <div className="py-6 px-6 bg-linear-to-r from-primary/8 to-accent/5 border-l-4 border-primary rounded-lg my-4">
              <p className="text-xl font-bold text-foreground leading-relaxed">
                Search is becoming everywhere.
              </p>
              <p className="text-xl font-bold text-foreground leading-relaxed mt-2">
                SEO + GEO is becoming decision intelligence.
              </p>
            </div>

            <div className="space-y-3 pt-2">
              <p className="text-lg font-semibold text-foreground">
                That&apos;s why we built an AI-first SEO + GEO platform.
              </p>
              <p className="text-lg leading-relaxed text-foreground/85">
                To help teams navigate the future of search with clarity, scale, and impact.
              </p>
            </div>

            <Button
              size="lg"
              className="text-base px-8 h-14 font-semibold rounded-xl shadow-md hover:shadow-lg transition-shadow mt-4"
              asChild
            >
              <Link href="/contact?mode=demo">
                Book a demo
                <ArrowRight className="w-4 h-4 ml-2" />
              </Link>
            </Button>
          </div>
        </div>
      </div>
    </section>
  )
}
