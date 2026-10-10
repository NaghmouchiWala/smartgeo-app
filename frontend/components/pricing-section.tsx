import Link from "next/link"
import { Check } from "lucide-react"

import { Reveal, RevealLine, SectionKicker } from "@/components/reveal"
import { getMarketingCopy } from "@/lib/marketing-copy"
import { getLocalizedPath, type MarketingLocale } from "@/lib/marketing-locale"
import { cn } from "@/lib/utils"

type PricingSectionProps = {
  locale: MarketingLocale
}

export function PricingSection({ locale }: PricingSectionProps) {
  const copy = getMarketingCopy(locale)

  return (
    <section id="pricing" className="section-shell section-seam section-tint relative">
      <div className="relative mx-auto max-w-7xl px-4 sm:px-6 lg:px-8">
        <div className="sec-head">
          <div>
            <Reveal index={0}>
              <SectionKicker num="07" label={copy.header.nav.pricing} />
            </Reveal>
            <h2 className="sec-title mt-7">
              <RevealLine index={1}>{copy.pricing.heading}</RevealLine>
            </h2>
          </div>

          <div className="flex flex-col items-start gap-6">
            <Reveal index={2}>
              <p className="sec-lede">{copy.pricing.subheading}</p>
            </Reveal>
            <Reveal index={3}>
              <span className="inline-flex items-center gap-2.5 rounded-full border border-[rgb(var(--c-chrome)/0.28)] bg-[rgb(var(--c-chrome)/0.06)] px-4 py-2 text-sm font-medium text-chrome">
                <span
                  aria-hidden="true"
                  className="relative h-1.5 w-1.5 flex-none rounded-full bg-[var(--chrome)] after:absolute after:inset-0 after:rounded-full after:bg-[var(--chrome)] after:content-[''] after:[animation:live-beat_2.4s_var(--e-out-quart)_infinite]"
                />
                {copy.pricing.annualDiscount}
              </span>
            </Reveal>
          </div>
        </div>

        <div className="mt-14 grid gap-4 sm:grid-cols-2 lg:mt-20 lg:grid-cols-3 xl:grid-cols-5 xl:gap-3">
          {copy.pricing.plans.map((plan, i) => {
            const featured = plan.highlighted
            const href = plan.sales
              ? `${getLocalizedPath(locale, "/contact")}?mode=sales`
              : getLocalizedPath(locale, "/signup")

            return (
              <Reveal key={plan.name} index={i} className="h-full">
                <article
                  className={cn(
                    "surface flex h-full flex-col p-6 xl:p-5",
                    featured &&
                      "border-[rgb(var(--c-chrome)/0.42)] bg-[radial-gradient(130%_70%_at_50%_0%,rgb(var(--c-chrome)/0.09),transparent_70%)] shadow-[0_28px_70px_-40px_rgb(255_255_255/0.28)] hover:border-[rgb(var(--c-chrome)/0.62)] lg:-translate-y-3",
                  )}
                >
                  <div className="mb-5 flex h-6 items-center">
                    {featured ? (
                      <span className="inline-flex items-center rounded-full bg-[var(--chrome)] px-2.5 py-1 text-[0.625rem] font-bold uppercase leading-none tracking-[0.16em] text-[var(--chrome-ink)]">
                        {copy.pricing.mostPopular}
                      </span>
                    ) : null}
                  </div>

                  <h3 className="text-lg font-semibold tracking-[-0.02em] text-ink-1">{plan.name}</h3>
                  <p className="mt-2 min-h-[2.75rem] text-sm leading-relaxed text-ink-3">{plan.description}</p>

                  <div className="mt-6 border-t border-hair pt-5">
                    <div className="flex items-baseline gap-1.5">
                      <span
                        className={cn(
                          "font-semibold tabular-nums leading-none tracking-[-0.03em] text-ink-1",
                          plan.custom ? "text-2xl" : "text-[2.25rem]",
                        )}
                      >
                        {plan.price}
                      </span>
                      {!plan.custom && plan.price !== "€0" && plan.price !== "0 €" ? (
                        <span className="text-sm text-ink-3">{copy.pricing.perMonth}</span>
                      ) : null}
                    </div>
                    {!plan.custom ? (
                      <p className="mt-3 text-xs text-ink-3">
                        {"priceNote" in plan ? plan.priceNote : copy.pricing.startingFrom}
                      </p>
                    ) : null}
                    {"annualPrice" in plan && plan.annualPrice ? (
                      <p className="mt-1.5 text-xs font-medium text-chrome">{plan.annualPrice}</p>
                    ) : null}
                  </div>

                  <ul className="mt-6 flex-1 border-t border-hair">
                    {plan.features.map((feature) => (
                      <li key={feature} className="flex items-start gap-2.5 border-b border-hair py-3">
                        <Check
                          aria-hidden="true"
                          strokeWidth={2.75}
                          className="mt-[0.2rem] h-3.5 w-3.5 shrink-0 text-chrome"
                        />
                        <span className="text-sm leading-snug text-ink-2">{feature}</span>
                      </li>
                    ))}
                  </ul>

                  <Link
                    href={href}
                    className={cn(
                      "btn-compact mt-6 w-full whitespace-normal text-center leading-snug",
                      featured ? "btn-solid" : "btn-ghost",
                    )}
                  >
                    {plan.cta}
                  </Link>
                </article>
              </Reveal>
            )
          })}
        </div>

        <Reveal index={5} className="mt-14 border-t border-hair pt-8">
          <p className="mx-auto max-w-3xl text-center text-sm leading-relaxed text-ink-3">{copy.pricing.indicative}</p>
        </Reveal>
      </div>
    </section>
  )
}
