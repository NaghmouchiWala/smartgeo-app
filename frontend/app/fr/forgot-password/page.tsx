import type { Metadata } from "next"

import { ForgotPasswordPageContent } from "@/components/forgot-password-page-content"

export const metadata: Metadata = {
  title: "Mot de passe oublie | SmartGEO",
}

export default function FrenchForgotPasswordPage() {
  return <ForgotPasswordPageContent locale="fr" />
}
