import type { Metadata } from "next"
import { OnboardingPageContent } from "@/components/onboarding-page-content"

export const metadata: Metadata = {
  title: "Configuration | SmartGEO",
}

export default function FrenchOnboardingPage() {
  return <OnboardingPageContent locale="fr" />
}
