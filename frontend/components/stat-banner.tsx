"use client"

import { TrendingUp } from "lucide-react"
import { Reveal } from "@/components/reveal"
import { getMarketingCopy } from "@/lib/marketing-copy"
import type { MarketingLocale } from "@/lib/marketing-locale"

type StatBannerProps = {
  locale: MarketingLocale
}

/**
 * Closing band of the hero.
 *
 * Deliberately not a floating card: it reuses the masthead's 7/5 split and the
 * same `lg:pl-14` gutter, so the divider here lands on the exact vertical
 * hairline the pipeline index hangs off above it.
 */
export function StatBanner({ locale }: StatBannerProps) {
  const copy = getMarketingCopy(locale)
  const countText = locale === "fr" ? "100 000+" : "100,000+"

  return (
    <div className="relative z-10 mt-20 lg:mt-28">
      <div className="mx-auto w-full max-w-7xl px-6 lg:px-8">
        <Reveal className="grid grid-cols-1 gap-y-10 border-t border-hair pt-12 lg:grid-cols-12 lg:gap-x-16">
          <div className="lg:col-span-7">
            <span className="inline-flex h-10 w-10 items-center justify-center rounded-[var(--r-2)] border border-hair bg-[rgb(var(--c-chrome)/0.08)]">
              <TrendingUp aria-hidden="true" className="h-[1.125rem] w-[1.125rem] text-chrome" strokeWidth={2} />
            </span>

            <div className="mt-7 text-[clamp(2.75rem,1.7rem+3.2vw,4.25rem)] leading-none font-semibold tracking-[-0.03em] tabular-nums text-ink-1">
              {countText}
            </div>

            <div className="mt-4 text-[0.6875rem] font-semibold tracking-[0.2em] text-ink-3 uppercase">
              {copy.statBanner.pagesOptimized}
            </div>
          </div>

          <div className="flex flex-col justify-end border-t border-hair pt-10 lg:col-span-5 lg:border-t-0 lg:border-l lg:pt-0 lg:pl-14">
            <p className="text-[clamp(1.5rem,1.05rem+1.5vw,2.15rem)] leading-[1.15] font-semibold tracking-[-0.028em] text-ink-1">
              {copy.statBanner.hoursPrefix}{" "}
              <span className="underline decoration-[rgb(var(--c-chrome)/0.4)] decoration-2 underline-offset-[0.14em]">
                {copy.statBanner.hoursHighlight}
              </span>
              {copy.statBanner.hoursSuffix ? <> {copy.statBanner.hoursSuffix}</> : null}
            </p>

            <div className="mt-4 text-[0.6875rem] font-semibold tracking-[0.2em] text-ink-3 uppercase">
              {copy.statBanner.caption}
            </div>
          </div>
        </Reveal>
      </div>
    </div>
  )
}
