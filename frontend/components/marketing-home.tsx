import { Header } from "@/components/header"
import { HeroSection } from "@/components/hero-section"
import { SearchEverywhereSection } from "@/components/search-everywhere-section"
import { ProofSection } from "@/components/proof-section"
import { HowItWorksSection } from "@/components/how-it-works-section"
import { DashboardMockup } from "@/components/dashboard-mockup"
import { AISection } from "@/components/ai-section"
import { IntegrationsSection } from "@/components/integrations-section"
import { PricingSection } from "@/components/pricing-section"
import { FAQSection } from "@/components/faq-section"
import { Footer } from "@/components/footer"
import { HtmlLang } from "@/components/html-lang"
import type { MarketingLocale } from "@/lib/marketing-locale"

type MarketingHomeProps = {
  locale: MarketingLocale
}

export function MarketingHome({ locale }: MarketingHomeProps) {
  return (
    <main className="min-h-screen overflow-x-hidden bg-background">
      <HtmlLang lang={locale} />
      <Header locale={locale} />
      <HeroSection locale={locale} />
      <SearchEverywhereSection locale={locale} />
      <ProofSection locale={locale} />
      <HowItWorksSection locale={locale} />
      <DashboardMockup locale={locale} />
      <AISection locale={locale} />
      <IntegrationsSection locale={locale} />
      <PricingSection locale={locale} />
      <FAQSection locale={locale} />
      <Footer locale={locale} />
    </main>
  )
}
