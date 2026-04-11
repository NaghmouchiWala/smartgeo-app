"use client"

import { TrendingUp } from "lucide-react"
import { getMarketingCopy } from "@/lib/marketing-copy"
import type { MarketingLocale } from "@/lib/marketing-locale"

type StatBannerProps = {
  locale: MarketingLocale
}

export function StatBanner({ locale }: StatBannerProps) {
  const copy = getMarketingCopy(locale)
  const countText = locale === "fr" ? "100 000+" : "100,000+"

  return (
    <div className="relative py-4 overflow-hidden">
      <div className="max-w-5xl mx-auto px-6 lg:px-8">
        <div className="relative">
          <div className="relative bg-linear-to-r from-primary via-primary/95 to-primary/90 rounded-2xl p-6 md:p-8 shadow-2xl border border-primary/20 overflow-hidden">
            <div className="absolute inset-0 opacity-10">
              <div className="absolute inset-0 bg-[radial-gradient(circle_at_50%_50%,rgba(255,255,255,0.8),transparent_50%)]" />
              <div className="absolute top-0 left-1/4 w-96 h-96 bg-white/20 rounded-full blur-3xl animate-pulse" />
              <div className="absolute bottom-0 right-1/4 w-80 h-80 bg-white/10 rounded-full blur-3xl animate-pulse" style={{ animationDelay: "1s" }} />
            </div>

            <div className="relative flex flex-col gap-5 text-center md:grid md:grid-cols-[auto_minmax(0,1fr)_1px_minmax(0,1.2fr)] md:items-center md:gap-0 md:text-left">
              <div className="shrink-0">
                <div className="w-16 h-16 bg-white/20 backdrop-blur-sm rounded-2xl flex items-center justify-center border border-white/30 shadow-lg">
                  <TrendingUp className="w-8 h-8 text-white" strokeWidth={2.5} />
                </div>
              </div>

              <div className="min-w-0 md:pr-6">
                <div className="inline-flex whitespace-nowrap font-bold text-white tracking-tight leading-none text-5xl md:text-[4rem] lg:text-[4.7rem] xl:text-7xl">
                  <span
                    className="inline-block animate-[pulse_3s_ease-in-out_infinite]"
                    style={{ animationDelay: "0.5s" }}
                  >
                    {countText}
                  </span>
                </div>
                <div className="whitespace-nowrap text-lg md:text-xl lg:text-2xl font-semibold text-white/95 tracking-wide mt-1 md:pl-3 lg:pl-2">
                  {copy.statBanner.pagesOptimized}
                </div>
              </div>

              <div className="hidden md:block shrink-0 self-stretch w-px bg-white/30" />

              <div className="min-w-0 md:pl-6">
                <div className="text-2xl md:text-[2.25rem] lg:text-[2.85rem] whitespace-nowrap font-bold text-white tracking-tight">
                  {copy.statBanner.hoursPrefix}{" "}
                  <span className="inline-block relative">
                    <span className="relative z-10">{copy.statBanner.hoursHighlight}</span>
                    <span className="absolute inset-0 bg-white/20 -skew-x-12 rounded" />
                  </span>
                  {copy.statBanner.hoursSuffix ? <>{" "}{copy.statBanner.hoursSuffix}</> : null}
                </div>
                <div className="text-sm md:text-base text-white/80 font-medium mt-1">
                  {copy.statBanner.caption}
                </div>
              </div>
            </div>
          </div>

          <div className="absolute inset-0 bg-primary/20 blur-2xl -z-10 scale-95" />
        </div>
      </div>
    </div>
  )
}
