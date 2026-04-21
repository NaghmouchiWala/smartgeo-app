import type { Metadata } from "next"

import { ForgotPasswordPageContent } from "@/components/forgot-password-page-content"

export const metadata: Metadata = {
  title: "Forgot Password | SmartGEO",
}

export default function ForgotPasswordPage() {
  return <ForgotPasswordPageContent locale="en" />
}
