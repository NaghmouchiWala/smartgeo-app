import type { Metadata } from "next"
import { MarketingHome } from "@/components/marketing-home"

export const metadata: Metadata = {
  title: "SmartGEO - Transformez vos insights SEO en croissance",
  description:
    "Plateforme SEO et GEO pour auditer les catalogues, prioriser les correctifs par impact business et déployer avec validation humaine.",
}

export default function FrenchHomePage() {
  return <MarketingHome locale="fr" />
}
