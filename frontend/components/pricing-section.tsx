import Link from "next/link"
import { Button } from "@/components/ui/button"
import { Card } from "@/components/ui/card"
import { Badge } from "@/components/ui/badge"
import { CheckCircle } from "lucide-react"

const plans = [
  {
    name: "Starter",
    price: "500 DT",
    description: "For growing catalogs",
    features: [
      "Up to 1,000 pages",
      "1 project",
      "Weekly crawl",
      "Core SEO + GEO audit",
      "CSV export",
      "Email support",
    ],
    cta: "Get Started",
    highlighted: false,
  },
  {
    name: "Growth",
    price: "1500 DT",
    description: "For serious e-commerce teams",
    features: [
      "Up to 10,000 pages",
      "Up to 5 projects",
      "Daily crawl",
      "Advanced action prioritization",
      "GSC integration",
      "API + CMS connectors (read-only)",
      "Priority support",
    ],
    cta: "Get Started",
    highlighted: true,
  },
  {
    name: "Enterprise",
    price: "Custom pricing",
    description: "High-volume catalogs & governance",
    features: [
      "Unlimited pages",
      "Unlimited projects",
      "Real-time monitoring",
      "Custom integrations",
      "SSO + audit logs",
      "Dedicated account manager",
      "SLA guarantee",
    ],
    cta: "Contact Sales",
    highlighted: false,
  },
]

export function PricingSection() {
  return (
    <section id="pricing" className="py-20 px-4 sm:px-6 lg:px-8 bg-muted/30">
      <div className="max-w-7xl mx-auto">
        <div className="text-center mb-12">
          <h2 className="text-3xl sm:text-4xl font-bold text-foreground mb-4">
            Transparent pricing
          </h2>
          <p className="text-lg text-muted-foreground max-w-2xl mx-auto">
            Choose the plan that fits your catalog size and team needs.
          </p>
        </div>
        
        <div className="grid md:grid-cols-3 gap-8 mb-8">
          {plans.map((plan) => (
            <Card
              key={plan.name}
              className={`p-6 relative ${
                plan.highlighted
                  ? "border-primary ring-1 ring-primary/20"
                  : "border-border"
              }`}
            >
              {plan.highlighted && (
                <Badge className="absolute -top-3 left-1/2 -translate-x-1/2">
                  Most Popular
                </Badge>
              )}
              
              <div className="mb-6">
                <h3 className="text-xl font-semibold text-foreground mb-1">{plan.name}</h3>
                <p className="text-sm text-muted-foreground mb-4">{plan.description}</p>
                <div className="flex items-baseline gap-1">
                  <span className="text-4xl font-bold text-foreground">{plan.price}</span>
                  {plan.price !== "Custom" && (
                    <span className="text-muted-foreground">/ month</span>
                  )}
                </div>
                {plan.price !== "Custom" && (
                  <p className="text-xs text-muted-foreground mt-1">Starting from</p>
                )}
              </div>
              
              <ul className="space-y-3 mb-6">
                {plan.features.map((feature) => (
                  <li key={feature} className="flex items-start gap-2">
                    <CheckCircle className="w-4 h-4 text-accent mt-0.5 shrink-0" />
                    <span className="text-sm text-foreground">{feature}</span>
                  </li>
                ))}
              </ul>
              
              <Button
                className="w-full"
                variant={plan.highlighted ? "default" : "outline"}
                asChild
              >
                <Link
                  href={
                    plan.cta === "Contact Sales"
                      ? "/contact?mode=sales"
                      : "/signup"
                  }
                >
                  {plan.cta}
                </Link>
              </Button>
            </Card>
          ))}
        </div>
        
        <p className="text-center text-sm text-muted-foreground">
          Indicative pricing. Final pricing depends on catalog size and integrations.
        </p>
      </div>
    </section>
  )
}
