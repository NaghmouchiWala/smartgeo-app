import type { Metadata } from "next"
import { SignupPageContent } from "@/components/signup-page-content"

export const metadata: Metadata = {
  title: "Inscription | SmartGEO",
}

export default function FrenchSignupPage() {
  return <SignupPageContent locale="fr" />
}
