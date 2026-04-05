"use client"

import { useSearchParams } from "next/navigation"
import { ContactForm } from "@/components/contact-form"
import type { MarketingLocale } from "@/lib/marketing-locale"

type ContactPageContentProps = {
  locale: MarketingLocale
}

export function ContactPageContent({ locale }: ContactPageContentProps) {
  const searchParams = useSearchParams()
  const modeParam = searchParams.get("mode")
  const mode = modeParam === "sales" ? "sales" : "demo"

  return <ContactForm mode={mode} locale={locale} />
}
