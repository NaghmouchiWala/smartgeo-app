import { CheckCircle, Brain, Shield, Eye } from "lucide-react"
import { Reveal, RevealLine, SectionKicker } from "@/components/reveal"
import { getMarketingCopy } from "@/lib/marketing-copy"
import type { MarketingLocale } from "@/lib/marketing-locale"

const featureIcons = [Eye, Shield, Brain]

type AISectionProps = {
  locale: MarketingLocale
}

export function AISection({ locale }: AISectionProps) {
  const copy = getMarketingCopy(locale)

  return (
    <section className="section-shell section-seam relative overflow-hidden">
      <div className="relative mx-auto w-full max-w-6xl px-4 sm:px-6 lg:px-8">
        {/* Head: number + label, two-line headline left, the long lede right. */}
        <div className="sec-head">
          <div>
            <SectionKicker num="05" />
            <h2 className="sec-title mt-8 max-w-[16ch]">
              <RevealLine index={0}>{copy.ai.heading}</RevealLine>
              <RevealLine index={1} className="text-chrome">
                {copy.ai.headingAccent}
              </RevealLine>
            </h2>
          </div>

          <Reveal as="p" index={2} className="sec-lede lg:pb-1">
            {copy.ai.description}
          </Reveal>
        </div>

        <div className="mt-16 grid grid-cols-1 gap-4 lg:mt-24 lg:grid-cols-12 lg:gap-6">
          {/* The guarantees. This is the one emphasised surface in the section:
              a chrome hairline over a 4% white wash, never a solid fill. */}
          <Reveal index={1} className="lg:col-span-5">
            <div className="surface-static h-full border-[rgb(var(--c-chrome)/0.35)] bg-[rgb(var(--c-chrome)/0.04)] p-7 sm:p-8">
              <ul className="flex flex-col">
                {copy.ai.bullets.map((bullet) => (
                  <li
                    key={bullet}
                    className="flex items-start gap-4 border-t border-[rgb(var(--c-chrome)/0.14)] py-5 first:border-t-0 first:pt-0 last:pb-0"
                  >
                    <CheckCircle aria-hidden="true" className="mt-0.5 h-[1.125rem] w-[1.125rem] shrink-0 text-chrome" />
                    <span className="text-[0.9375rem] leading-[1.65] text-ink-1">{bullet}</span>
                  </li>
                ))}
              </ul>
            </div>
          </Reveal>

          {/* Three explainability cards, staggered behind the panel. */}
          <div className="grid gap-4 lg:col-span-7 lg:grid-rows-3">
            {copy.ai.features.map((feature, index) => {
              const Icon = featureIcons[index]
              return (
                <Reveal as="article" key={feature.title} index={index + 2} className="h-full">
                  <div className="surface flex h-full items-start gap-5 p-6 sm:p-7">
                    <span
                      aria-hidden="true"
                      className="flex h-11 w-11 shrink-0 items-center justify-center rounded-[var(--r-3)] border border-[rgb(var(--c-chrome)/0.18)] bg-[rgb(var(--c-chrome)/0.1)]"
                    >
                      <Icon className="h-5 w-5 text-chrome" />
                    </span>

                    <div className="min-w-0">
                      <h3 className="text-[1.0625rem] leading-snug font-semibold tracking-[-0.02em] text-ink-1">
                        {feature.title}
                      </h3>
                      <p className="mt-2.5 text-sm leading-[1.7] text-ink-2">{feature.description}</p>
                    </div>
                  </div>
                </Reveal>
              )
            })}
          </div>
        </div>
      </div>
    </section>
  )
}
