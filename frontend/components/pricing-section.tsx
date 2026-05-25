import Link from "next/link"
import { Button } from "@/components/ui/button"
import { Card } from "@/components/ui/card"
import { Badge } from "@/components/ui/badge"
import { CheckCircle } from "lucide-react"
import { getMarketingCopy } from "@/lib/marketing-copy"
import { getLocalizedPath, type MarketingLocale } from "@/lib/marketing-locale"

type PricingSectionProps = {
  locale: MarketingLocale
}

export function PricingSection({ locale }: PricingSectionProps) {
  const copy = getMarketingCopy(locale)

  return (
    <section id="pricing" className="py-20 px-4 sm:px-6 lg:px-8 bg-muted/30">
      <div className="max-w-7xl mx-auto">
        <div className="text-center mb-12">
          <h2 className="text-3xl sm:text-4xl font-bold text-foreground mb-4">{copy.pricing.heading}</h2>
          <p className="text-lg text-muted-foreground max-w-2xl mx-auto">{copy.pricing.subheading}</p>
          <p className="mt-4 inline-flex rounded-full border border-primary/20 bg-primary/5 px-4 py-2 text-sm font-medium text-primary">
            {copy.pricing.annualDiscount}
          </p>
        </div>

        <div className="grid gap-5 sm:grid-cols-2 lg:grid-cols-3 xl:grid-cols-5 mb-8">
          {copy.pricing.plans.map((plan) => (
            <Card key={plan.name} className={`p-5 relative flex h-full flex-col ${plan.highlighted ? "border-primary ring-1 ring-primary/20" : "border-border"}`}>
              {plan.highlighted && <Badge className="absolute -top-3 left-1/2 -translate-x-1/2">{copy.pricing.mostPopular}</Badge>}

              <div className="mb-6">
                <h3 className="text-xl font-semibold text-foreground mb-1">{plan.name}</h3>
                <p className="text-sm text-muted-foreground mb-4">{plan.description}</p>
                <div className="flex items-baseline gap-1">
                  <span className="text-4xl font-bold text-foreground">{plan.price}</span>
                  {!plan.custom && plan.price !== "€0" && plan.price !== "0 €" && (
                    <span className="text-muted-foreground">{copy.pricing.perMonth}</span>
                  )}
                </div>
                {!plan.custom && (
                  <p className="text-xs text-muted-foreground mt-1">
                    {"priceNote" in plan ? plan.priceNote : copy.pricing.startingFrom}
                  </p>
                )}
                {"annualPrice" in plan && plan.annualPrice && (
                  <p className="text-xs font-medium text-primary mt-2">{plan.annualPrice}</p>
                )}
              </div>

              <ul className="space-y-3 mb-6 flex-1">
                {plan.features.map((feature) => (
                  <li key={feature} className="flex items-start gap-2">
                    <CheckCircle className="w-4 h-4 text-accent mt-0.5 shrink-0" />
                    <span className="text-sm text-foreground">{feature}</span>
                  </li>
                ))}
              </ul>

              <Button className="w-full" variant={plan.highlighted ? "default" : "outline"} asChild>
                <Link href={plan.sales ? `${getLocalizedPath(locale, "/contact")}?mode=sales` : getLocalizedPath(locale, "/signup")}>{plan.cta}</Link>
              </Button>
            </Card>
          ))}
        </div>

        <p className="text-center text-sm text-muted-foreground">{copy.pricing.indicative}</p>
      </div>
    </section>
  )
}
