import { Search, TrendingUp, UserCheck, Rocket } from "lucide-react"

const steps = [
  {
    icon: Search,
    title: "Deep Audit",
    description: "Structured crawl analyzing meta tags, schema markup, canonicals, pagination, and more.",
  },
  {
    icon: TrendingUp,
    title: "Revenue Prioritization",
    description: "Cross-reference GSC + GA4 data to estimate the business impact of each fix.",
  },
  {
    icon: UserCheck,
    title: "Human Validation",
    description: "Every recommended action passes through a validation queue before deployment.",
  },
  {
    icon: Rocket,
    title: "Controlled Deployment",
    description: "Deploy via API, CMS connector, or export as CSV / Git PR. You stay in control.",
  },
]

export function HowItWorksSection() {
  return (
    <section id="how-it-works" className="py-20 px-4 sm:px-6 lg:px-8 bg-muted/30">
      <div className="max-w-7xl mx-auto">
        <div className="text-center mb-16">
          <h2 className="text-3xl sm:text-4xl font-bold text-foreground mb-4">
            How it works
          </h2>
          <p className="text-lg text-muted-foreground max-w-2xl mx-auto">
            From audit to deployment in four transparent steps.
          </p>
        </div>
        
        <div className="grid grid-cols-1 md:grid-cols-2 lg:grid-cols-4 gap-8">
          {steps.map((step, index) => (
            <div key={step.title} className="relative">
              <div className="bg-card rounded-xl p-6 border border-border h-full">
                <div className="flex items-center gap-3 mb-4">
                  <div className="w-10 h-10 rounded-lg bg-primary/10 flex items-center justify-center">
                    <step.icon className="w-5 h-5 text-primary" />
                  </div>
                  <span className="text-xs font-semibold text-muted-foreground uppercase tracking-wider">
                    Step {index + 1}
                  </span>
                </div>
                <h3 className="text-lg font-semibold text-foreground mb-2">
                  {step.title}
                </h3>
                <p className="text-muted-foreground text-sm leading-relaxed">
                  {step.description}
                </p>
              </div>
            </div>
          ))}
        </div>
      </div>
    </section>
  )
}
