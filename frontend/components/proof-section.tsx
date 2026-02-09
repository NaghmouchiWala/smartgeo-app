import { Card } from "@/components/ui/card"
import { Shield, Eye, FileText, History } from "lucide-react"

const proofs = [
  {
    icon: Shield,
    title: "Works with large catalogs",
    description: "Designed to handle 100K+ pages without performance degradation.",
  },
  {
    icon: Eye,
    title: "GEO proxy metrics",
    description: "Track answer-first readiness, entity coverage, and citation readiness without black-box promises.",
  },
  {
    icon: FileText,
    title: "Explainable scoring",
    description: "Every recommendation includes the rule that triggered it and confidence level.",
  },
  {
    icon: History,
    title: "History & traceability",
    description: "Full audit log of all actions, approvals, and deployments for compliance.",
  },
]

const platforms = [
  "Shopify",
  "WooCommerce",
  "PrestaShop",
  "Magento",
  "Google Search Console",
  "GA4",
]

export function ProofSection() {
  return (
    <section className="py-16 px-4 sm:px-6 lg:px-8 bg-muted/30">
      <div className="max-w-7xl mx-auto">
        <div className="text-center mb-12">
          <h2 className="text-2xl sm:text-3xl font-bold text-foreground mb-4">
            Designed for e-commerce at scale
          </h2>
          <p className="text-muted-foreground max-w-2xl mx-auto">
            Built for teams who need reliability, transparency, and control over their SEO operations.
          </p>
        </div>

        <div className="grid grid-cols-1 md:grid-cols-2 lg:grid-cols-4 gap-6 mb-10">
          {proofs.map((proof) => (
            <Card key={proof.title} className="p-6 bg-card border-border">
              <proof.icon className="w-8 h-8 text-primary mb-4" />
              <h3 className="font-semibold text-foreground mb-2">{proof.title}</h3>
              <p className="text-sm text-muted-foreground leading-relaxed">
                {proof.description}
              </p>
            </Card>
          ))}
        </div>

        <div className="text-center">
          <p className="text-sm text-muted-foreground">
            <span className="font-medium text-foreground">Compatible: </span>
            {platforms.map((platform, index) => (
              <span key={platform}>
                {platform}
                {index < platforms.length - 1 && (
                  <span className="mx-1 text-border">/</span>
                )}
              </span>
            ))}
          </p>
        </div>
      </div>
    </section>
  )
}
