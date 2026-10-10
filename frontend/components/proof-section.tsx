import { Shield, Eye, FileText, History } from "lucide-react"
import { Reveal, SectionKicker } from "@/components/reveal"
import { getMarketingCopy } from "@/lib/marketing-copy"
import type { MarketingLocale } from "@/lib/marketing-locale"

const proofIcons = [Shield, Eye, FileText, History]
const platforms = ["Shopify", "WooCommerce", "PrestaShop", "Magento", "Google Search Console", "GA4"]

type ProofSectionProps = {
  locale: MarketingLocale
}

export function ProofSection({ locale }: ProofSectionProps) {
  const copy = getMarketingCopy(locale)

  return (
    <section className="section-shell section-seam section-tint relative overflow-hidden">
      <div className="relative mx-auto max-w-6xl px-6 lg:px-8">
        {/* Head: number + label, headline left, lede right. */}
        <div className="sec-head">
          <div>
            <SectionKicker num="02" />
            <Reveal as="h2" index={1} className="sec-title mt-8 max-w-[18ch]">
              {copy.proof.heading}
            </Reveal>
          </div>

          <Reveal as="p" index={2} className="sec-lede lg:pb-1">
            {copy.proof.subheading}
          </Reveal>
        </div>

        {/* Four proof tiles. */}
        <div className="mt-16 grid grid-cols-1 gap-4 sm:grid-cols-2 lg:mt-20 lg:grid-cols-4">
          {copy.proof.cards.map((proof, index) => {
            const Icon = proofIcons[index]
            return (
              <Reveal as="article" key={proof.title} index={index + 1} className="h-full">
                <div className="surface flex h-full flex-col p-7">
                  <span
                    aria-hidden="true"
                    className="flex h-11 w-11 items-center justify-center rounded-[var(--r-3)] border border-[rgb(var(--c-chrome)/0.18)] bg-[rgb(var(--c-chrome)/0.1)]"
                  >
                    <Icon className="h-5 w-5 text-chrome" />
                  </span>

                  <h3 className="mt-8 text-[1.0625rem] leading-snug font-semibold tracking-[-0.02em] text-ink-1">
                    {proof.title}
                  </h3>
                  <p className="mt-3 text-sm leading-[1.7] text-ink-2">{proof.description}</p>
                </div>
              </Reveal>
            )
          })}
        </div>

        {/* Compatibility strip. */}
        <Reveal index={5} className="mt-16 border-t border-hair pt-8 lg:mt-20">
          <div className="flex flex-col gap-x-8 gap-y-4 sm:flex-row sm:items-baseline">
            <span className="shrink-0 text-sm font-medium text-ink-1">{copy.proof.compatibleLabel}</span>
            <ul className="flex flex-wrap items-baseline gap-x-3 gap-y-2">
              {platforms.map((platform, index) => (
                <li key={platform} className="flex items-baseline gap-3">
                  <span className="text-sm text-ink-3 transition-colors duration-[var(--t-hover)] ease-[var(--e-out-quart)] hover:text-[var(--ink-1)]">
                    {platform}
                  </span>
                  {index < platforms.length - 1 ? (
                    <span aria-hidden="true" className="text-ink-4">
                      /
                    </span>
                  ) : null}
                </li>
              ))}
            </ul>
          </div>
        </Reveal>
      </div>
    </section>
  )
}
