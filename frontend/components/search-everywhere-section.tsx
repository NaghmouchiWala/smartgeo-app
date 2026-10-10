"use client"

import Link from "next/link"
import { ArrowRight } from "lucide-react"
import { Reveal, RevealLine, SectionKicker } from "@/components/reveal"
import { getMarketingCopy } from "@/lib/marketing-copy"
import { getLocalizedPath, type MarketingLocale } from "@/lib/marketing-locale"

type SearchEverywhereSectionProps = {
  locale: MarketingLocale
}

export function SearchEverywhereSection({ locale }: SearchEverywhereSectionProps) {
  const copy = getMarketingCopy(locale)
  const contactPath = `${getLocalizedPath(locale, "/contact")}?mode=demo`

  return (
    <section className="section-shell section-seam relative overflow-hidden">
      <div className="relative mx-auto max-w-6xl px-6 lg:px-8">
        <div className="grid grid-cols-1 gap-14 lg:grid-cols-[minmax(0,0.92fr)_minmax(0,1.08fr)] lg:gap-x-14">
          {/* Statement column: number, label, two-line headline. */}
          <div className="lg:sticky lg:top-32 lg:self-start">
            <SectionKicker num="01" label={copy.search.badge} />

            <h2 className="mt-9 text-[clamp(2.4rem,1.35rem+3.5vw,3.9rem)] leading-[1.04] font-semibold tracking-[-0.028em] text-ink-3">
              <RevealLine index={0}>{copy.search.titleLine1}</RevealLine>
              <RevealLine index={1} className="text-ink-1">
                {copy.search.titleLine2}
              </RevealLine>
            </h2>
          </div>

          {/* Measured reading column. */}
          <div className="max-w-[46ch] lg:border-l lg:border-l-[var(--hair)] lg:pl-14">
            <Reveal index={0}>
              <p className="text-xl leading-[1.4] font-semibold tracking-[-0.02em] text-ink-1 sm:text-[1.375rem]">
                {copy.search.lead}
              </p>
            </Reveal>

            <div className="mt-7 space-y-6">
              <Reveal index={1}>
                <p className="sec-lede">{copy.search.paragraph1}</p>
              </Reveal>
              <Reveal index={2}>
                <p className="sec-lede">{copy.search.paragraph2}</p>
              </Reveal>
              <Reveal index={3}>
                <p className="sec-lede">{copy.search.paragraph3}</p>
              </Reveal>
            </div>

            <Reveal index={4} className="mt-12 border-l-2 border-[var(--chrome)] pl-6">
              <p className="text-[1.375rem] leading-[1.35] font-semibold tracking-[-0.024em] text-ink-1 sm:text-2xl">
                {copy.search.emphasis1}
              </p>
              <p className="mt-3 text-[1.375rem] leading-[1.35] font-semibold tracking-[-0.024em] text-ink-1 sm:text-2xl">
                {copy.search.emphasis2}
              </p>
            </Reveal>

            <Reveal index={5} className="mt-12 border-t border-hair pt-10">
              <p className="text-lg leading-snug font-semibold tracking-[-0.015em] text-ink-1">
                {copy.search.closingLead}
              </p>
              <p className="sec-lede mt-3">{copy.search.closingText}</p>
            </Reveal>

            <Reveal index={6} className="mt-9">
              <Link href={contactPath} className="btn-ghost btn-lg group">
                {copy.search.cta}
                <ArrowRight aria-hidden="true" className="btn-arrow h-4 w-4" />
              </Link>
            </Reveal>
          </div>
        </div>
      </div>
    </section>
  )
}
