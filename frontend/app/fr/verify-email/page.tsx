import type { Metadata } from "next"

import { VerifyEmailPageContent } from "@/components/verify-email-page-content"

export const metadata: Metadata = {
  title: "Verification e-mail | SmartGEO",
}

export default function FrenchVerifyEmailPage() {
  return <VerifyEmailPageContent locale="fr" />
}
