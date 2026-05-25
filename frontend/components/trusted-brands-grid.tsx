"use client"

import React from "react"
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
import type { MarketingLocale } from "@/lib/marketing-locale"

type Brand = {
  name: string
  icon?: SimpleIcon
  fallbackText?: string
  fallbackBg?: string
  fallbackFg?: string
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
  { name: "Ahrefs", fallbackText: "ah", fallbackBg: "#ff8800", fallbackFg: "#ffffff" },
  { name: "Framer", icon: siFramer },
  { name: "Linear", icon: siLinear },
  { name: "Segment", fallbackText: "S", fallbackBg: "#0f172a", fallbackFg: "#ffffff" },
  { name: "Intercom", icon: siIntercom },
  { name: "Amplitude", fallbackText: "A", fallbackBg: "#5b4cf0", fallbackFg: "#ffffff" },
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

function BrandMark({ brand }: { brand: Brand }) {
  return (
    <div className="flex min-w-0 items-center gap-3">
      <div className="flex h-11 w-11 shrink-0 items-center justify-center rounded-2xl border border-slate-200 bg-white shadow-[0_12px_30px_-24px_rgba(15,23,42,0.55)]">
        {brand.icon ? (
          <svg
            aria-hidden="true"
            viewBox="0 0 24 24"
            className="h-5 w-5"
            style={{ fill: `#${brand.icon.hex}` }}
          >
            <path d={brand.icon.path} />
          </svg>
        ) : (
          <span
            className="inline-flex h-7 min-w-7 items-center justify-center rounded-full px-1.5 text-[11px] font-black tracking-tight uppercase"
            style={{
              backgroundColor: brand.fallbackBg ?? "#0f172a",
              color: brand.fallbackFg ?? "#ffffff",
            }}
          >
            {brand.fallbackText ?? brand.name.slice(0, 1)}
          </span>
        )}
      </div>
      <div className="min-w-0">
        <div className="truncate text-[18px] font-semibold tracking-tight text-slate-800">{brand.name}</div>
      </div>
    </div>
  )
}

function BrandCard({ brand, badgeLabel }: { brand: Brand; badgeLabel: string }) {
  return (
    <div className="w-73 shrink-0 px-3 py-3">
      <div className="relative flex h-24 items-center rounded-3xl border border-slate-200/90 bg-white/95 px-5 shadow-[0_24px_50px_-34px_rgba(15,23,42,0.45)] transition-transform duration-200 hover:-translate-y-0.5">
        <BrandMark brand={brand} />
        {brand.hasCaseStudy ? (
          <span className="absolute right-5 bottom-4 inline-flex shrink-0 items-center gap-1 rounded-full border border-rose-200 bg-rose-50 px-2.5 py-1 text-[9px] font-bold tracking-[0.12em] text-rose-600 uppercase">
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
    <div className="flex overflow-hidden border-b border-slate-200 bg-[linear-gradient(180deg,rgba(255,255,255,1),rgba(248,250,252,0.9))]">
      <div
        className="flex px-8"
        style={{
          animation: `marquee-left ${durationSec}s linear infinite`,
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

const SECTION_STYLE: React.CSSProperties = {
  background:
    "linear-gradient(180deg, rgba(248,250,252,0.72) 0%, rgba(255,255,255,0.96) 16%, rgba(248,250,252,0.94) 100%)",
  borderTop: "1px solid rgba(148,163,184,0.18)",
  borderBottom: "1px solid rgba(148,163,184,0.26)",
}

export function TrustedBrandsGrid({ locale }: TrustedBrandsGridProps) {
  const sectionCopy = copy[locale]

  return (
    <section className="relative w-full overflow-hidden" style={SECTION_STYLE}>
      <div className="pointer-events-none absolute inset-x-0 top-0 h-10 bg-linear-to-b from-slate-100/40 via-white/50 to-transparent" />
      <div className="pointer-events-none absolute inset-x-0 top-0 h-px bg-linear-to-r from-transparent via-slate-300/30 to-transparent" />
      <div className="pointer-events-none absolute inset-x-0 bottom-0 h-16 bg-linear-to-b from-transparent via-white/35 to-slate-50/45" />

      <div className="relative z-20 mx-auto max-w-4xl px-6 pt-11 pb-9 text-center">
        <div className="mb-4 inline-flex items-center gap-2 rounded-full border border-slate-300 bg-white px-4 py-1.5 shadow-[0_18px_40px_-30px_rgba(15,23,42,0.5)]">
          <span className="h-2 w-2 rounded-full bg-emerald-500" />
          <p className="text-[11px] font-bold tracking-[0.24em] text-slate-700 uppercase">
            {sectionCopy.eyebrow}
          </p>
        </div>

        <h2 className="mx-auto max-w-3xl text-[1.9rem] font-bold leading-[1.08] tracking-tight text-slate-950 sm:text-[2.35rem]">
          {sectionCopy.headingPrefix}{" "}
          <span className="bg-linear-to-r from-indigo-700 via-blue-700 to-cyan-700 bg-clip-text text-transparent">
            {sectionCopy.headingAccent}
          </span>
          {sectionCopy.headingSuffix ? ` ${sectionCopy.headingSuffix}` : null}
        </h2>

        <p className="mx-auto mt-4 max-w-2xl text-[15px] leading-7 font-medium text-slate-600 sm:text-base">
          {sectionCopy.subcopy}
        </p>
      </div>

      <div className="relative max-w-full overflow-hidden border-t border-slate-200/75">
        <div className="pointer-events-none absolute inset-y-0 left-0 z-10 w-24 bg-linear-to-r from-white via-white/90 to-transparent" />
        <div className="pointer-events-none absolute inset-y-0 right-0 z-10 w-24 bg-linear-to-l from-white via-white/90 to-transparent" />

        <MarqueeRow items={row1Brands} badgeLabel={sectionCopy.caseStudy} durationSec={38} />
        <MarqueeRow items={row2Brands} badgeLabel={sectionCopy.caseStudy} durationSec={44} delayMs={22000} />
      </div>

      <div className="h-6" />
    </section>
  )
}
