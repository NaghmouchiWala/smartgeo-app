import {
  siGoogleanalytics,
  siGooglesearchconsole,
  siNextdotjs,
  siPrestashop,
  siShopify,
  siWoocommerce,
  type SimpleIcon,
} from "simple-icons"
import { Reveal, RevealLine, SectionKicker } from "@/components/reveal"
import { getMarketingCopy } from "@/lib/marketing-copy"
import type { MarketingLocale } from "@/lib/marketing-locale"

type Integration = {
  name: string
  /** Monogram fallback for brands simple-icons does not ship (trademark). */
  logo: string
  icon?: SimpleIcon
}

const integrations: Integration[] = [
  { name: "Shopify", logo: "S", icon: siShopify },
  { name: "WooCommerce", logo: "W", icon: siWoocommerce },
  { name: "PrestaShop", logo: "P", icon: siPrestashop },
  { name: "Adobe Commerce", logo: "A" },
  { name: "Google Search Console", logo: "G", icon: siGooglesearchconsole },
  { name: "Google Analytics 4", logo: "GA", icon: siGoogleanalytics },
  { name: "Next.js / Headless", logo: "N", icon: siNextdotjs },
]

type IntegrationsSectionProps = {
  locale: MarketingLocale
}

export function IntegrationsSection({ locale }: IntegrationsSectionProps) {
  const copy = getMarketingCopy(locale)

  return (
    <section id="integrations" className="section-shell section-tint section-seam">
      <div className="relative mx-auto w-full max-w-7xl px-4 sm:px-6 lg:px-8">
        <div className="sec-head">
          <div>
            <SectionKicker num="06" label={copy.header.nav.integrations} />
            <h2 className="sec-title mt-8 max-w-[18ch]">
              <RevealLine>{copy.integrations.heading}</RevealLine>
            </h2>
          </div>

          <Reveal as="p" index={2} className="sec-lede lg:pb-1">
            {copy.integrations.subheading}
          </Reveal>
        </div>

        {/* A wall of square marks: logo centred, name pinned to the bottom edge.
            Ink-3 at rest, chrome on hover - the only accent in the section. */}
        <ul className="mt-16 grid list-none grid-cols-2 gap-3 sm:grid-cols-3 sm:gap-4 lg:mt-24 lg:grid-cols-4 xl:grid-cols-7">
          {integrations.map((integration, index) => (
            <Reveal as="li" key={integration.name} index={(index % 8) + 1} className="group">
              <div className="surface relative flex aspect-square w-full items-center justify-center px-3 pb-10">
                <span
                  aria-hidden="true"
                  className="flex items-center justify-center text-ink-3 transition-colors duration-[var(--t-hover)] ease-[var(--e-out-quart)] group-hover:text-[var(--chrome)]"
                >
                  {integration.icon ? (
                    <svg viewBox="0 0 24 24" fill="currentColor" className="h-8 w-8 lg:h-9 lg:w-9">
                      <path d={integration.icon.path} />
                    </svg>
                  ) : (
                    <span className="text-2xl leading-none font-semibold tracking-[-0.03em]">{integration.logo}</span>
                  )}
                </span>

                <span className="absolute inset-x-3 bottom-4 text-center text-xs leading-[1.4] font-medium tracking-[-0.01em] text-ink-3 transition-colors duration-[var(--t-hover)] ease-[var(--e-out-quart)] group-hover:text-[var(--ink-1)]">
                  {integration.name}
                </span>
              </div>
            </Reveal>
          ))}
        </ul>
      </div>
    </section>
  )
}
