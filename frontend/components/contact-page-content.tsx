"use client"

import { useSearchParams } from "next/navigation"
import { ContactForm } from "@/components/contact-form"

export function ContactPageContent() {
  const searchParams = useSearchParams()
  const modeParam = searchParams.get("mode")
  const mode = modeParam === "sales" ? "sales" : "demo"

  return <ContactForm mode={mode} />
}
