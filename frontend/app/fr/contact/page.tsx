import { Suspense } from "react"
import type { Metadata } from "next"
import { Header } from "@/components/header"
import { Footer } from "@/components/footer"
import { ContactPageContent } from "@/components/contact-page-content"

export const metadata: Metadata = {
  title: "Contact | SmartGEO",
  description: "Contactez notre equipe commerciale ou demandez une demo de SmartGEO.",
}

export default function FrenchContactPage() {
  return (
    <main className="min-h-screen bg-background">
      <Header locale="fr" />
      <section className="px-6 pt-32 pb-20 lg:px-8 lg:pt-40 lg:pb-28">
        <div className="mx-auto max-w-5xl">
          <Suspense>
            <ContactPageContent locale="fr" />
          </Suspense>
        </div>
      </section>
      <Footer locale="fr" />
    </main>
  )
}
