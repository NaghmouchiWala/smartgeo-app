import type { Metadata } from "next"
import { LoginPageContent } from "@/components/login-page-content"

export const metadata: Metadata = {
  title: "Connexion | SmartGEO",
}

export default function FrenchLoginPage() {
  return <LoginPageContent locale="fr" />
}
