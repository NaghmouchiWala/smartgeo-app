import { Suspense } from "react"
import type { Metadata } from "next"
import { Header } from "@/components/header"
import { Footer } from "@/components/footer"
import { ContactPageContent } from "@/components/contact-page-content"

export const metadata: Metadata = {
  title: "Contact | SmartGEO",
  description: "Contact our sales team or request a demo of SmartGEO. See how AI agents automate SEO and GEO for your organization.",
}

export default function ContactPage() {
  return (
    <main className="min-h-screen bg-background">
      <Header locale="en" />
      <section className="px-6 pt-32 pb-20 lg:px-8 lg:pt-40 lg:pb-28">
        <div className="mx-auto max-w-5xl">
          <Suspense>
            <ContactPageContent locale="en" />
          </Suspense>
        </div>
      </section>
      <Footer locale="en" />
    </main>
  )
}
