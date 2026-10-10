import { getMarketingCopy } from "@/lib/marketing-copy"
import { Reveal, RevealLine, SectionKicker } from "@/components/reveal"
import type { MarketingLocale } from "@/lib/marketing-locale"

type HowItWorksSectionProps = {
  locale: MarketingLocale
}

export function HowItWorksSection({ locale }: HowItWorksSectionProps) {
  const copy = getMarketingCopy(locale)

  return (
    <section id="how-it-works" className="section-shell section-tint section-seam">
      <div className="relative mx-auto w-full max-w-7xl px-4 sm:px-6 lg:px-8">
        <div className="sec-head">
          <div className="flex flex-col gap-6">
            <SectionKicker num="03" />
            <h2 className="sec-title">
              <RevealLine>{copy.how.heading}</RevealLine>
            </h2>
          </div>

          <Reveal index={1} className="lg:pb-1">
            <p className="sec-lede">{copy.how.subheading}</p>
          </Reveal>
        </div>

        {/* Numbered sequence. gap-x stays 0 so the hairline reads as one
            continuous rule through the row on desktop, and as one vertical
            spine down the left edge on mobile. */}
        <ol className="mt-16 grid list-none grid-cols-1 gap-0 md:grid-cols-2 md:gap-y-14 lg:mt-24 lg:grid-cols-4">
          {copy.how.steps.map((step, index) => (
            <Reveal
              as="li"
              key={step.title}
              index={index + 1}
              className="group relative border-l border-hair pb-12 pl-6 last:pb-0 md:border-l-0 md:border-t md:pb-0 md:pl-0 md:pr-8 md:pt-8 lg:pr-10 lg:pt-9"
            >
              {/* Chrome node: a short segment sitting on the connector. */}
              <span
                aria-hidden="true"
                className="absolute top-0 left-[-1px] h-10 w-px bg-[var(--chrome)] md:top-[-1px] md:left-0 md:h-px md:w-10"
              />

              <div className="flex items-baseline gap-3">
                <span
                  aria-hidden="true"
                  style={{ color: "var(--chrome)" }}
                  className="text-[2.75rem] leading-none font-semibold tracking-[-0.04em] tabular-nums opacity-25 transition-opacity duration-[240ms] ease-[cubic-bezier(0.25,1,0.5,1)] group-hover:opacity-60 lg:text-[3.25rem]"
                >
                  {String(index + 1).padStart(2, "0")}
                </span>
                <span className="text-[0.6875rem] font-bold tracking-[0.2em] text-ink-3 uppercase">
                  {copy.how.stepLabel} {index + 1}
                </span>
              </div>

              <h3 className="mt-7 text-[1.0625rem] font-semibold tracking-[-0.02em] text-ink-1">{step.title}</h3>
              <p className="mt-3 text-sm leading-[1.75] text-ink-2">{step.description}</p>
            </Reveal>
          ))}
        </ol>
      </div>
    </section>
  )
}
