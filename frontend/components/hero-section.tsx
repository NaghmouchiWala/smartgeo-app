"use client"

import Link from "next/link"
import { Button } from "@/components/ui/button"
import { ArrowRight, Search } from "lucide-react"
import { StatBanner } from "@/components/stat-banner"
import { TrustedBrandsGrid } from "@/components/trusted-brands-grid"
import { getMarketingCopy } from "@/lib/marketing-copy"
import { getLocalizedPath, type MarketingLocale } from "@/lib/marketing-locale"

type HeroSectionProps = {
  locale: MarketingLocale
}

export function HeroSection({ locale }: HeroSectionProps) {
  const copy = getMarketingCopy(locale)
  const signupPath = getLocalizedPath(locale, "/signup")
  const contactPath = `${getLocalizedPath(locale, "/contact")}?mode=demo`

  return (
    <>
      <section className="relative overflow-hidden pt-24 pb-12 lg:pt-32 lg:pb-16">
        <div className="absolute inset-0">
          <div className="absolute inset-0 bg-linear-to-br from-indigo-50/90 via-background to-white" />
          <div className="absolute -top-24 -left-24 h-96 w-96 rounded-full bg-indigo-100/50 blur-3xl" />
          <div className="absolute top-16 right-0 h-72 w-72 rounded-full bg-amber-100/35 blur-3xl" />
        </div>

        <div className="absolute bottom-0 left-0 right-0 h-40 opacity-20">
          <svg className="h-full w-full" viewBox="0 0 1440 160" fill="none" xmlns="http://www.w3.org/2000/svg" preserveAspectRatio="none">
            <path d="M0 80C180 40 360 120 540 80C720 40 900 120 1080 80C1260 40 1350 100 1440 80V160H0V80Z" fill="currentColor" className="text-border" />
            <path d="M0 100C240 60 480 140 720 100C960 60 1200 140 1440 100V160H0V100Z" fill="currentColor" className="text-muted/30" />
          </svg>
        </div>

        <div className="relative mx-auto max-w-5xl px-6 lg:px-8">
          <div className="text-center">
            <div className="mb-8 inline-flex items-center gap-2.5 rounded-full bg-primary/10 px-5 py-2.5 text-base font-medium text-foreground">
              <Search className="h-4 w-4 text-primary" />
              <span>{copy.hero.badge}</span>
            </div>

            <h1 className="mb-5 text-4xl leading-[1.12] font-bold tracking-tight text-foreground sm:text-5xl lg:text-[3.6rem] xl:text-[4rem]">
              {copy.hero.title}
              <br />
              <span className="mt-3 inline-flex w-fit max-w-[92vw] items-center justify-center rounded-2xl bg-amber-200/80 px-5 py-2 text-[clamp(2.15rem,4.35vw,4.05rem)] leading-[1.05] whitespace-nowrap sm:px-6">
                {copy.hero.highlight}
              </span>
            </h1>

            <p className="mb-9 text-xl font-medium text-primary sm:text-2xl">{copy.hero.subtitle}</p>

            <div className="mb-10 flex flex-wrap items-center justify-center gap-2 text-sm text-muted-foreground">
              {copy.hero.flow.map((step, index) => (
                <div key={step} className="contents">
                  <span className="rounded-full border border-border bg-card px-3 py-1.5">{step}</span>
                  {index < copy.hero.flow.length - 1 ? <ArrowRight className="h-3 w-3 text-muted-foreground/50" /> : null}
                </div>
              ))}
            </div>

            <div className="mb-14 flex flex-col items-center justify-center gap-4 sm:flex-row">
              <Button size="lg" className="h-14 rounded-xl px-8 text-base font-semibold shadow-sm" asChild>
                <Link href={signupPath}>
                  {copy.hero.primaryCta}
                  <ArrowRight className="ml-2 h-4 w-4" />
                </Link>
              </Button>
              <Button variant="outline" size="lg" className="h-14 rounded-xl border-2 bg-card px-8 text-base font-semibold hover:bg-muted" asChild>
                <Link href={contactPath}>{copy.hero.secondaryCta}</Link>
              </Button>
            </div>
          </div>
        </div>

        <StatBanner locale={locale} />
      </section>
      <TrustedBrandsGrid locale={locale} />
    </>
  )
}
