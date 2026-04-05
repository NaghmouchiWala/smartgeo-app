import { CheckCircle, Brain, Shield, Eye } from "lucide-react"
import { getMarketingCopy } from "@/lib/marketing-copy"
import type { MarketingLocale } from "@/lib/marketing-locale"

const featureIcons = [Eye, Shield, Brain]

type AISectionProps = {
  locale: MarketingLocale
}

export function AISection({ locale }: AISectionProps) {
  const copy = getMarketingCopy(locale)

  return (
    <section className="py-20 px-4 sm:px-6 lg:px-8 bg-muted/30">
      <div className="max-w-7xl mx-auto">
        <div className="grid lg:grid-cols-2 gap-12 items-center">
          <div>
            <h2 className="text-3xl sm:text-4xl font-bold text-foreground mb-4 leading-tight">
              {copy.ai.heading}{" "}
              <span className="text-primary">{copy.ai.headingAccent}</span>
            </h2>
            <p className="text-lg text-muted-foreground mb-8 leading-relaxed">{copy.ai.description}</p>

            <ul className="space-y-4">
              {copy.ai.bullets.map((bullet) => (
                <li key={bullet} className="flex items-start gap-3">
                  <CheckCircle className="w-5 h-5 text-accent mt-0.5 shrink-0" />
                  <span className="text-foreground">{bullet}</span>
                </li>
              ))}
            </ul>
          </div>

          <div className="grid gap-6">
            {copy.ai.features.map((feature, index) => {
              const Icon = featureIcons[index]
              return (
                <div key={feature.title} className="bg-card rounded-xl p-6 border border-border">
                  <div className="flex items-start gap-4">
                    <div className="w-10 h-10 rounded-lg bg-primary/10 flex items-center justify-center shrink-0">
                      <Icon className="w-5 h-5 text-primary" />
                    </div>
                    <div>
                      <h3 className="font-semibold text-foreground mb-1">{feature.title}</h3>
                      <p className="text-sm text-muted-foreground">{feature.description}</p>
                    </div>
                  </div>
                </div>
              )
            })}
          </div>
        </div>
      </div>
    </section>
  )
}
