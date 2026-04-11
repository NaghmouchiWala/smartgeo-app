import { SupademoEmbed } from "@/components/supademo-embed"
import { getMarketingCopy } from "@/lib/marketing-copy"
import type { MarketingLocale } from "@/lib/marketing-locale"

const SUPADEMO_EMBED_URL = "https://app.supademo.com/embed/cmnpxt3oo91q6aburc8md7g4t?embed_v=2&utm_source=embed"
const SUPADEMO_TITLE = "Monitor, Optimize, and Publish SEO Recommendations"

type DashboardMockupProps = {
  locale: MarketingLocale
}

export function DashboardMockup({ locale }: DashboardMockupProps) {
  const copy = getMarketingCopy(locale)

  return (
    <section id="features" className="relative overflow-hidden px-4 py-20 sm:px-6 lg:px-8">
      <div className="absolute inset-0 bg-[radial-gradient(circle_at_top,rgba(99,102,241,0.08),transparent_42%)]" />
      <div className="relative mx-auto max-w-7xl">
        <div className="mb-12 text-center">
          <h2 className="mb-4 text-3xl font-bold text-foreground sm:text-4xl">{copy.dashboard.heading}</h2>
          <p className="mx-auto max-w-2xl text-lg text-muted-foreground">{copy.dashboard.subheading}</p>
        </div>

        <SupademoEmbed
          src={SUPADEMO_EMBED_URL}
          title={SUPADEMO_TITLE}
          ratio={1.6}
          maxViewportHeight="80vh"
        />
      </div>
    </section>
  )
}
