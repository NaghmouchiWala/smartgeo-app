import { getMarketingCopy } from "@/lib/marketing-copy"
import type { MarketingLocale } from "@/lib/marketing-locale"

const integrations = [
  { name: "Shopify", logo: "S" },
  { name: "WooCommerce", logo: "W" },
  { name: "PrestaShop", logo: "P" },
  { name: "Adobe Commerce", logo: "A" },
  { name: "Google Search Console", logo: "G" },
  { name: "Google Analytics 4", logo: "GA" },
  { name: "Next.js / Headless", logo: "N" },
]

type IntegrationsSectionProps = {
  locale: MarketingLocale
}

export function IntegrationsSection({ locale }: IntegrationsSectionProps) {
  const copy = getMarketingCopy(locale)

  return (
    <section id="integrations" className="py-20 px-4 sm:px-6 lg:px-8">
      <div className="max-w-7xl mx-auto text-center">
        <h2 className="text-3xl sm:text-4xl font-bold text-foreground mb-4">{copy.integrations.heading}</h2>
        <p className="text-lg text-muted-foreground max-w-2xl mx-auto mb-12">{copy.integrations.subheading}</p>

        <div className="flex flex-wrap justify-center gap-6">
          {integrations.map((integration) => (
            <div key={integration.name} className="flex items-center gap-3 px-6 py-4 bg-card rounded-lg border border-border hover:border-primary/30 transition-colors">
              <div className="w-10 h-10 rounded-md bg-muted flex items-center justify-center font-semibold text-foreground text-sm">
                {integration.logo}
              </div>
              <span className="font-medium text-foreground">{integration.name}</span>
            </div>
          ))}
        </div>
      </div>
    </section>
  )
}
