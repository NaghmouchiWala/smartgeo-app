import type { Metadata } from "next"

import { VerifyEmailPageContent } from "@/components/verify-email-page-content"

export const metadata: Metadata = {
  title: "Verify Email | SmartGEO",
}

export default function VerifyEmailPage() {
  return <VerifyEmailPageContent locale="en" />
}
