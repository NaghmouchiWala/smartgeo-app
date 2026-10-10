import Link from "next/link"
import { BrandLogo } from "@/components/brand-logo"
import { Reveal } from "@/components/reveal"
import { getMarketingCopy } from "@/lib/marketing-copy"
import { getMarketingHomePath, type MarketingLocale } from "@/lib/marketing-locale"

type FooterProps = {
  locale: MarketingLocale
}

const HEADING_CLASS =
  "text-[0.6875rem] font-bold uppercase tracking-[0.2em] text-ink-3"

const LINK_CLASS =
  "inline-flex text-sm leading-none text-ink-2 transition-colors duration-[240ms] [transition-timing-function:var(--e-out-quart)] hover:text-chrome"

const SOCIAL_CLASS =
  "grid h-10 w-10 place-items-center rounded-full border border-hair text-ink-4 transition-[color,border-color,transform] duration-[240ms] [transition-timing-function:var(--e-out-quart)] hover:-translate-y-0.5 hover:border-hair-2 hover:text-chrome"

export function Footer({ locale }: FooterProps) {
  const copy = getMarketingCopy(locale)
  const homePath = getMarketingHomePath(locale)

  const columns = [
    {
      heading: copy.footer.product,
      links: [
        { href: "#how-it-works", label: copy.footer.links.howItWorks },
        { href: "#features", label: copy.footer.links.features },
        { href: "#integrations", label: copy.footer.links.integrations },
        { href: "#pricing", label: copy.footer.links.pricing },
      ],
    },
    {
      heading: copy.footer.company,
      links: [
        { href: "#", label: copy.footer.links.about },
        { href: "#", label: copy.footer.links.blog },
        { href: "#", label: copy.footer.links.careers },
        { href: "#", label: copy.footer.links.contact },
      ],
    },
    {
      heading: copy.footer.legal,
      links: [
        { href: "#", label: copy.footer.links.privacy },
        { href: "#", label: copy.footer.links.security },
        { href: "#", label: copy.footer.links.terms },
      ],
    },
  ]

  return (
    <footer className="section-sunken relative isolate border-t border-hair">
      {/* Hairline that catches a trace of the accent at the left edge. */}
      <div
        aria-hidden="true"
        className="pointer-events-none absolute inset-x-0 top-0 h-px"
        style={{ background: "linear-gradient(90deg, rgb(var(--c-chrome) / 0.5), transparent 38%)" }}
      />

      <div className="mx-auto max-w-7xl px-4 pb-10 pt-20 sm:px-6 lg:px-8 lg:pb-12 lg:pt-24">
        <div className="grid gap-x-10 gap-y-14 sm:grid-cols-2 lg:grid-cols-[minmax(0,1.35fr)_repeat(3,minmax(0,0.72fr))] lg:gap-x-12">
          <Reveal index={0} className="sm:col-span-2 lg:col-span-1">
            <Link href={homePath} className="inline-flex items-center">
              <BrandLogo iconClassName="h-9 w-[132px]" />
            </Link>
            <p className="mt-6 max-w-[34ch] text-sm leading-[1.7] text-ink-3">{copy.footer.tagline}</p>
          </Reveal>

          {columns.map((column, columnIndex) => (
            <Reveal key={column.heading} index={columnIndex + 1}>
              <h4 className={HEADING_CLASS}>{column.heading}</h4>
              <ul className="mt-6 space-y-4">
                {column.links.map((link) => (
                  <li key={`${column.heading}-${link.label}`}>
                    <Link href={link.href} className={LINK_CLASS}>
                      {link.label}
                    </Link>
                  </li>
                ))}
              </ul>
            </Reveal>
          ))}
        </div>

        <Reveal
          index={4}
          className="mt-20 flex flex-col items-start gap-6 border-t border-hair pt-8 sm:flex-row sm:items-center sm:justify-between lg:mt-24"
        >
          <p className="text-[0.8125rem] leading-none text-ink-3">
            &copy; {new Date().getFullYear()} Epoxa. {copy.footer.rights}
          </p>

          <div className="flex items-center gap-3">
            <Link href="#" className={SOCIAL_CLASS}>
              <span className="sr-only">Twitter</span>
              <svg className="h-4 w-4" fill="currentColor" viewBox="0 0 24 24" aria-hidden="true">
                <path d="M18.244 2.25h3.308l-7.227 8.26 8.502 11.24H16.17l-5.214-6.817L4.99 21.75H1.68l7.73-8.835L1.254 2.25H8.08l4.713 6.231zm-1.161 17.52h1.833L7.084 4.126H5.117z" />
              </svg>
            </Link>
            <Link href="#" className={SOCIAL_CLASS}>
              <span className="sr-only">LinkedIn</span>
              <svg className="h-4 w-4" fill="currentColor" viewBox="0 0 24 24" aria-hidden="true">
                <path d="M20.447 20.452h-3.554v-5.569c0-1.328-.027-3.037-1.852-3.037-1.853 0-2.136 1.445-2.136 2.939v5.667H9.351V9h3.414v1.561h.046c.477-.9 1.637-1.85 3.37-1.85 3.601 0 4.267 2.37 4.267 5.455v6.286zM5.337 7.433c-1.144 0-2.063-.926-2.063-2.065 0-1.138.92-2.063 2.063-2.063 1.14 0 2.064.925 2.064 2.063 0 1.139-.925 2.065-2.064 2.065zm1.782 13.019H3.555V9h3.564v11.452zM22.225 0H1.771C.792 0 0 .774 0 1.729v20.542C0 23.227.792 24 1.771 24h20.451C23.2 24 24 23.227 24 22.271V1.729C24 .774 23.2 0 22.222 0h.003z" />
              </svg>
            </Link>
          </div>
        </Reveal>
      </div>
    </footer>
  )
}
