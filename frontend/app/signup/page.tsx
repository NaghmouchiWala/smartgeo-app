import type { Metadata } from "next"
import { SignupPageContent } from "@/components/signup-page-content"

export const metadata: Metadata = {
  title: "Sign Up | SmartGEO",
}

export default function SignupPage() {
  return <SignupPageContent locale="en" />
}
