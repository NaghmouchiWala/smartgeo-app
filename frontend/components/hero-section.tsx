"use client"

import type { CSSProperties } from "react"
import Link from "next/link"
import { ArrowRight } from "lucide-react"
import { StatBanner } from "@/components/stat-banner"
import { TrustedBrandsGrid } from "@/components/trusted-brands-grid"
import { getMarketingCopy } from "@/lib/marketing-copy"
import { getLocalizedPath, type MarketingLocale } from "@/lib/marketing-locale"

type HeroSectionProps = {
  locale: MarketingLocale
}

/**
 * Hero masthead.
 *
 * The hero opens the numbered editorial sequence that sections 01-08 continue,
 * so it uses the same grammar as `SectionKicker` (numeral, label, hairline that
 * draws itself in) rather than a centred badge. Everything above the fold is
 * animated with the `.hero-*` CSS animations instead of the IntersectionObserver
 * `Reveal` primitive: the hero is already in view on load, so waiting for an
 * observer callback just costs a frame of blank text.
 */
export function HeroSection({ locale }: HeroSectionProps) {
  const copy = getMarketingCopy(locale)
  const signupPath = getLocalizedPath(locale, "/signup")
  const contactPath = `${getLocalizedPath(locale, "/contact")}?mode=demo`
  const flowSteps = copy.hero.flow

  return (
    <>
      <section className="relative isolate overflow-hidden pt-28 pb-12 sm:pt-32 lg:pt-40 lg:pb-16">
        {/* Hero-local ambient: white key light top-left, cool right, masked grid, faint noise. */}
        <div aria-hidden="true" className="ambient">
          <div className="ambient-glow ambient-glow--key -top-[22rem] -left-[18rem] h-[48rem] w-[48rem]" />
          <div className="ambient-glow ambient-glow--cool top-[2rem] -right-[16rem] h-[40rem] w-[40rem]" />
          <div className="ambient-grid ambient-grid--hero" />
          <div className="ambient-noise" />
        </div>

        <div className="relative z-10 mx-auto w-full max-w-7xl px-6 lg:px-8">
          <div className="sec-kicker">
            <span className="sec-num">00</span>
            <span>{copy.hero.badge}</span>
            <span aria-hidden="true" className="hero-rule" />
          </div>

          {/* Asymmetric masthead: type reads across 7 columns, the pipeline
              index hangs off a hairline in the remaining 5. */}
          <div className="mt-11 grid grid-cols-1 gap-x-16 gap-y-12 lg:mt-14 lg:grid-cols-12">
            <div className="lg:col-span-7">
              <h1 className="max-w-[16ch] text-[clamp(2.4rem,1.1rem+4.1vw,4rem)] leading-[1.03] font-semibold tracking-[-0.035em] text-ink-3">
                <span className="hero-mask">
                  <span>{copy.hero.title}</span>
                </span>
                <span className="hero-mask text-ink-1" style={{ "--i": 1 } as CSSProperties}>
                  <span>{copy.hero.highlight}</span>
                </span>
              </h1>

              <p
                className="hero-step mt-9 max-w-[44ch] text-lg leading-[1.7] text-ink-2"
                style={{ "--i": 3 } as CSSProperties}
              >
                {copy.hero.subtitle}
              </p>

              <div
                className="hero-step mt-11 flex flex-col items-stretch gap-4 sm:flex-row sm:items-center sm:gap-8"
                style={{ "--i": 4 } as CSSProperties}
              >
                <Link href={signupPath} className="btn-solid btn-lg group">
                  {copy.hero.primaryCta}
                  <ArrowRight aria-hidden="true" className="btn-arrow h-4 w-4" />
                </Link>
                <Link href={contactPath} className="hero-link group">
                  {copy.hero.secondaryCta}
                  <ArrowRight aria-hidden="true" className="btn-arrow h-3.5 w-3.5" />
                </Link>
              </div>
            </div>

            {/* The flow, as an index rather than a conveyor of pills: the run
                order is carried by the numerals, so nothing wraps into an
                orphan and no arrow ever points at empty space. */}
            <ol className="lg:col-span-5 lg:border-l lg:border-hair lg:pt-1 lg:pl-14">
              {flowSteps.map((step, index) => (
                <li
                  key={step}
                  className="hero-step group flex items-baseline gap-5 border-t border-hair py-3.5 last:border-b"
                  style={{ "--i": index + 4 } as CSSProperties}
                >
                  <span className="font-data text-[0.6875rem] leading-none tabular-nums text-ink-3 transition-colors duration-[var(--t-hover)] group-hover:text-[var(--chrome)]">
                    {String(index + 1).padStart(2, "0")}
                  </span>
                  <span className="text-[0.9375rem] leading-none text-ink-2 transition-colors duration-[var(--t-hover)] group-hover:text-[var(--ink-1)]">
                    {step}
                  </span>
                </li>
              ))}
            </ol>
          </div>
        </div>

        <StatBanner locale={locale} />
      </section>
      <TrustedBrandsGrid locale={locale} />
    </>
  )
}
