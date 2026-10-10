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
    <main className="relative isolate min-h-screen overflow-x-hidden bg-background">
      <HtmlLang lang={locale} />

      {/* Page-wide ambient field: sits behind every section, never interactive. */}
      <div aria-hidden="true" className="ambient pointer-events-none fixed inset-0 -z-10">
        <div className="ambient-glow ambient-glow--key -left-[14rem] -top-[16rem] h-[44rem] w-[44rem]" />
        <div className="ambient-glow ambient-glow--cool -right-[10rem] top-[22%] h-[36rem] w-[36rem]" />
        <div className="ambient-grid" />
        <div className="ambient-noise" />
      </div>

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
