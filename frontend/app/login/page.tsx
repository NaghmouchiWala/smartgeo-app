import type { Metadata } from "next"
import { LoginPageContent } from "@/components/login-page-content"

export const metadata: Metadata = {
  title: "Login | SmartGEO",
}

export default function LoginPage() {
  return <LoginPageContent locale="en" />
}
