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

export default function Home() {
  return (
    <main className="min-h-screen bg-background">
      <Header />
      <HeroSection />
      <SearchEverywhereSection />
      <ProofSection />
      <HowItWorksSection />
      <DashboardMockup />
      <AISection />
      <IntegrationsSection />
      <PricingSection />
      <FAQSection />
      <Footer />
    </main>
  )
}
