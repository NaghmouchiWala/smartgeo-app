import { SupademoEmbed } from "@/components/supademo-embed"
import { Reveal, RevealLine, SectionKicker } from "@/components/reveal"
import { getMarketingCopy } from "@/lib/marketing-copy"
import type { MarketingLocale } from "@/lib/marketing-locale"

const SUPADEMO_EMBED_URL = "https://app.supademo.com/embed/cmnpxt3oo91q6aburc8md7g4t?embed_v=2&utm_source=embed"
const SUPADEMO_TITLE = "Monitor, Optimize, and Publish SEO Recommendations"
const SUPADEMO_RATIO = 1.6
const SUPADEMO_MAX_VIEWPORT_HEIGHT = "80vh"

/** Three muted chrome dots: no traffic-light colours, just descending ink. */
const CHROME_DOTS = [0.2, 0.14, 0.1]

type DashboardMockupProps = {
  locale: MarketingLocale
}

export function DashboardMockup({ locale }: DashboardMockupProps) {
  const copy = getMarketingCopy(locale)

  return (
    <section id="features" className="section-shell section-seam relative overflow-hidden">
      <div className="relative mx-auto w-full max-w-7xl px-4 sm:px-6 lg:px-8">
        <div className="sec-head">
          <div className="flex flex-col gap-6">
            <SectionKicker num="04" label={copy.header.nav.features} />
            <h2 className="sec-title">
              <RevealLine>{copy.dashboard.heading}</RevealLine>
            </h2>
          </div>

          <Reveal index={1} className="lg:pb-1">
            <p className="sec-lede">{copy.dashboard.subheading}</p>
          </Reveal>
        </div>

        <Reveal variant="reveal-scale" index={2} className="relative mt-16 lg:mt-24">
          {/* Soft white bloom behind the frame so it detaches from the canvas.
              Sized to spill past the panel edges - the panel itself is opaque. */}
          <div
            aria-hidden="true"
            className="ambient-glow ambient-glow--key pointer-events-none absolute -inset-x-12 top-[28%] -bottom-16 sm:-inset-x-20"
          />

          <div
            className="panel mx-auto"
            style={{
              width: `min(100%, calc(${SUPADEMO_MAX_VIEWPORT_HEIGHT} * ${SUPADEMO_RATIO} + 1.5rem))`,
              boxShadow:
                "0 48px 120px -64px rgb(255 255 255 / 0.18), 0 40px 90px -50px rgb(0 0 0 / 0.85)",
            }}
          >
            {/* top hairline catchlight */}
            <span
              aria-hidden="true"
              className="pointer-events-none absolute inset-x-0 top-0 h-px bg-[linear-gradient(90deg,transparent,rgb(var(--c-fg)/0.22),transparent)]"
            />

            {/* window chrome */}
            <div className="flex items-center gap-3 border-b border-hair bg-[rgb(var(--c-fg)/0.02)] px-4 py-3.5 sm:gap-5 sm:px-5">
              <div className="flex flex-none items-center gap-2">
                {CHROME_DOTS.map((alpha) => (
                  <span
                    key={alpha}
                    aria-hidden="true"
                    className="h-2.5 w-2.5 rounded-full"
                    style={{ backgroundColor: `rgb(var(--c-fg) / ${alpha})` }}
                  />
                ))}
              </div>

              <span className="min-w-0 shrink truncate text-[0.8125rem] font-medium tracking-[-0.01em] text-ink-3">
                {SUPADEMO_TITLE}
              </span>

              <span
                aria-hidden="true"
                className="ml-auto flex shrink-0 items-center gap-2 rounded-full border border-hair bg-sunken px-3 py-1.5"
              >
                <span className="live-dot" />
              </span>
            </div>

            {/* viewport */}
            <div className="bg-sunken p-2 sm:p-3">
              <SupademoEmbed
                src={SUPADEMO_EMBED_URL}
                title={SUPADEMO_TITLE}
                ratio={SUPADEMO_RATIO}
                maxViewportHeight={SUPADEMO_MAX_VIEWPORT_HEIGHT}
              />
            </div>
          </div>
        </Reveal>
      </div>
    </section>
  )
}
