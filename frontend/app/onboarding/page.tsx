import type { Metadata } from "next"
import { OnboardingPageContent } from "@/components/onboarding-page-content"

export const metadata: Metadata = {
  title: "Onboarding | SmartGEO",
}

export default function OnboardingPage() {
  return <OnboardingPageContent locale="en" />
}
