"use client"

import type { CSSProperties } from "react"
import {
  siDatadog,
  siFigma,
  siFramer,
  siHubspot,
  siIntercom,
  siLinear,
  siMixpanel,
  siNotion,
  siShopify,
  siSnowflake,
  siStripe,
  siVercel,
  siWebflow,
  type SimpleIcon,
} from "simple-icons"
import { Reveal, SectionKicker } from "@/components/reveal"
import type { MarketingLocale } from "@/lib/marketing-locale"

type Brand = {
  name: string
  icon?: SimpleIcon
  fallbackText?: string
  hasCaseStudy?: boolean
}

type TrustedBrandsGridProps = {
  locale: MarketingLocale
}

const row1Brands: Brand[] = [
  { name: "Webflow", icon: siWebflow, hasCaseStudy: true },
  { name: "Shopify", icon: siShopify, hasCaseStudy: true },
  { name: "HubSpot", icon: siHubspot },
  { name: "Notion", icon: siNotion, hasCaseStudy: true },
  { name: "Stripe", icon: siStripe, hasCaseStudy: true },
  { name: "Figma", icon: siFigma },
  { name: "Vercel", icon: siVercel },
  { name: "Datadog", icon: siDatadog },
]

const row2Brands: Brand[] = [
  { name: "Snowflake", icon: siSnowflake },
  { name: "Mixpanel", icon: siMixpanel },
  { name: "Ahrefs", fallbackText: "ah" },
  { name: "Framer", icon: siFramer },
  { name: "Linear", icon: siLinear },
  { name: "Segment", fallbackText: "S" },
  { name: "Intercom", icon: siIntercom },
  { name: "Amplitude", fallbackText: "A" },
]

const copy = {
  en: {
    eyebrow: "Trusted worldwide",
    headingPrefix: "Trusted by",
    headingAccent: "forward-thinking",
    headingSuffix: "brands",
    subcopy: "Operators, commerce teams, and growth-led companies use SmartGEO to ship AI-first SEO faster.",
    caseStudy: "Case Study",
  },
  fr: {
    eyebrow: "Adopté à l'international",
    headingPrefix: "Adopté par des marques",
    headingAccent: "visionnaires",
    headingSuffix: "",
    subcopy: "Des équipes produit, e-commerce et croissance utilisent SmartGEO pour accélérer une exécution SEO orientée IA.",
    caseStudy: "Cas client",
  },
} as const

/** Both edges of the wall dissolve into the page instead of being covered by a scrim. */
const EDGE_MASK: CSSProperties = {
  WebkitMaskImage: "linear-gradient(90deg, transparent 0%, #000 9%, #000 91%, transparent 100%)",
  maskImage: "linear-gradient(90deg, transparent 0%, #000 9%, #000 91%, transparent 100%)",
}

function BrandMark({ brand }: { brand: Brand }) {
  return (
    <div className="flex min-w-0 items-center gap-3.5">
      <span className="flex h-11 w-11 shrink-0 items-center justify-center rounded-[var(--r-3)] border border-hair bg-[rgb(var(--c-fg)/0.03)] text-[var(--ink-4)] transition-colors duration-[var(--t-hover)] ease-[var(--e-out-quart)] group-hover:text-[var(--ink-1)]">
        {brand.icon ? (
          <svg aria-hidden="true" viewBox="0 0 24 24" className="h-5 w-5" fill="currentColor">
            <path d={brand.icon.path} />
          </svg>
        ) : (
          <span className="text-[11px] font-bold tracking-[0.06em] uppercase">
            {brand.fallbackText ?? brand.name.slice(0, 1)}
          </span>
        )}
      </span>
      <span className="min-w-0 truncate text-[17px] font-semibold tracking-[-0.02em] text-[var(--ink-3)] transition-colors duration-[var(--t-hover)] ease-[var(--e-out-quart)] group-hover:text-[var(--ink-1)]">
        {brand.name}
      </span>
    </div>
  )
}

function BrandCard({ brand, badgeLabel }: { brand: Brand; badgeLabel: string }) {
  return (
    <div className="w-73 shrink-0 px-3 py-3">
      <div className="surface group relative flex h-24 items-center px-5">
        <BrandMark brand={brand} />
        {brand.hasCaseStudy ? (
          <span className="absolute right-5 bottom-4 inline-flex shrink-0 items-center gap-1 rounded-full border border-[rgb(var(--c-chrome)/0.24)] bg-[rgb(var(--c-chrome)/0.1)] px-2.5 py-1 text-[9px] font-bold tracking-[0.12em] text-chrome uppercase">
            {badgeLabel}
            <svg
              className="h-2.5 w-2.5"
              viewBox="0 0 10 10"
              fill="none"
              stroke="currentColor"
              strokeWidth="2"
              strokeLinecap="round"
              strokeLinejoin="round"
            >
              <path d="M2 5h6M6 3l2 2-2 2" />
            </svg>
          </span>
        ) : null}
      </div>
    </div>
  )
}

function MarqueeRow({
  items,
  badgeLabel,
  durationSec,
  delayMs = 0,
}: {
  items: Brand[]
  badgeLabel: string
  durationSec: number
  delayMs?: number
}) {
  const doubled = [...items, ...items]

  return (
    <div className="flex overflow-hidden">
      <div
        className="animate-marquee-left flex w-max hover:[animation-play-state:paused]"
        style={{
          animationDuration: `${durationSec}s`,
          animationDelay: `-${delayMs}ms`,
          willChange: "transform",
        }}
      >
        {doubled.map((brand, idx) => (
          <BrandCard key={`${brand.name}-${idx}`} brand={brand} badgeLabel={badgeLabel} />
        ))}
      </div>
    </div>
  )
}

export function TrustedBrandsGrid({ locale }: TrustedBrandsGridProps) {
  const sectionCopy = copy[locale]

  return (
    <section className="section-seam bg-sunken relative w-full overflow-hidden border-b border-hair">
      <div className="relative z-10 mx-auto w-full max-w-7xl px-6 pt-20 pb-14 lg:px-8 lg:pt-24">
        <div className="sec-head">
          <div className="flex flex-col gap-7">
            <SectionKicker label={sectionCopy.eyebrow} />
            <h2 className="sec-title max-w-[18ch] text-ink-3">
              {sectionCopy.headingPrefix}{" "}
              <span className="text-ink-1">
                {sectionCopy.headingAccent}
                {sectionCopy.headingSuffix ? <> {sectionCopy.headingSuffix}</> : null}
              </span>
            </h2>
          </div>

          <Reveal index={1} className="lg:pb-1">
            <p className="sec-lede">{sectionCopy.subcopy}</p>
          </Reveal>
        </div>
      </div>

      <Reveal index={3} className="relative border-t border-hair pb-4" style={EDGE_MASK}>
        <MarqueeRow items={row1Brands} badgeLabel={sectionCopy.caseStudy} durationSec={38} />
        <div aria-hidden="true" className="h-px bg-[var(--hair)]" />
        <MarqueeRow items={row2Brands} badgeLabel={sectionCopy.caseStudy} durationSec={44} delayMs={22000} />
      </Reveal>
    </section>
  )
}
