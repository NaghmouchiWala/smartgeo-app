import { CheckCircle, Brain, Shield, Eye } from "lucide-react"

const features = [
  {
    icon: Eye,
    title: "Explainable scoring (0–100)",
    description: "Every recommendation comes with a detailed breakdown of why it matters.",
  },
  {
    icon: Shield,
    title: "No uncontrolled generation",
    description: "Our system uses deterministic rules and light NLP—never injects content without approval.",
  },
  {
    icon: Brain,
    title: "Human-in-the-loop by design",
    description: "Every action requires validation. You review, approve, and control deployment.",
  },
]

export function AISection() {
  return (
    <section className="py-20 px-4 sm:px-6 lg:px-8 bg-muted/30">
      <div className="max-w-7xl mx-auto">
        <div className="grid lg:grid-cols-2 gap-12 items-center">
          <div>
            <h2 className="text-3xl sm:text-4xl font-bold text-foreground mb-4 leading-tight">
              AI-assisted analysis.{" "}
              <span className="text-primary">Explainable decisions.</span>
            </h2>
            <p className="text-lg text-muted-foreground mb-8 leading-relaxed">
              We use lightweight NLP and deterministic rules to analyze your site. No content is ever
              {" "}injected without your explicit validation. Every score has a clear explanation. GEO insights are proxy indicators, not guaranteed AI citations.
            </p>

            <ul className="space-y-4">
              <li className="flex items-start gap-3">
                <CheckCircle className="w-5 h-5 text-accent mt-0.5 shrink-0" />
                <span className="text-foreground">Rule-based analysis with transparent scoring methodology</span>
              </li>
              <li className="flex items-start gap-3">
                <CheckCircle className="w-5 h-5 text-accent mt-0.5 shrink-0" />
                <span className="text-foreground">No generative AI content—recommendations only</span>
              </li>
              <li className="flex items-start gap-3">
                <CheckCircle className="w-5 h-5 text-accent mt-0.5 shrink-0" />
                <span className="text-foreground">Full audit trail for compliance and governance</span>
              </li>
            </ul>
          </div>

          <div className="grid gap-6">
            {features.map((feature) => (
              <div
                key={feature.title}
                className="bg-card rounded-xl p-6 border border-border"
              >
                <div className="flex items-start gap-4">
                  <div className="w-10 h-10 rounded-lg bg-primary/10 flex items-center justify-center shrink-0">
                    <feature.icon className="w-5 h-5 text-primary" />
                  </div>
                  <div>
                    <h3 className="font-semibold text-foreground mb-1">{feature.title}</h3>
                    <p className="text-sm text-muted-foreground">{feature.description}</p>
                  </div>
                </div>
              </div>
            ))}
          </div>
        </div>
      </div>
    </section>
  )
}
