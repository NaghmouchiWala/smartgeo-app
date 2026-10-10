"use client"

import { Accordion, AccordionContent, AccordionItem, AccordionTrigger } from "@/components/ui/accordion"
import { Reveal, RevealLine, SectionKicker } from "@/components/reveal"
import { getMarketingCopy } from "@/lib/marketing-copy"
import type { MarketingLocale } from "@/lib/marketing-locale"

type FAQSectionProps = {
  locale: MarketingLocale
}

export function FAQSection({ locale }: FAQSectionProps) {
  const copy = getMarketingCopy(locale)

  return (
    <section id="faq" className="section-shell section-seam relative">
      <div className="relative mx-auto w-full max-w-6xl px-4 sm:px-6 lg:px-8">
        <div className="grid gap-12 lg:grid-cols-[minmax(0,0.82fr)_minmax(0,1.18fr)] lg:gap-16 xl:gap-24">
          {/* Head: stacks in its own column and stays with the reader while the list scrolls. */}
          <div className="sec-head sec-head--stack lg:sticky lg:top-32 lg:self-start">
            <Reveal index={0}>
              <SectionKicker num="08" label={copy.header.nav.faq} />
            </Reveal>

            <h2 className="sec-title mt-7">
              <RevealLine index={1}>{copy.faq.heading}</RevealLine>
            </h2>

            <Reveal as="p" index={2} className="sec-lede mt-6">
              {copy.faq.subheading}
            </Reveal>
          </div>

          {/* List: no boxes - a hairline rule above every row, one closing rule below. */}
          <Accordion type="single" collapsible className="w-full border-b border-hair">
            {copy.faq.items.map((faq, index) => (
              <Reveal key={faq.question} index={index} className="border-t border-hair">
                <AccordionItem value={`item-${index}`} className="border-b-0">
                  <AccordionTrigger
                    className={[
                      "items-start gap-6 rounded-md py-6 text-left text-[1.0625rem] font-semibold leading-snug tracking-[-0.012em]",
                      "text-[var(--ink-2)] transition-colors duration-[240ms] ease-[cubic-bezier(0.25,1,0.5,1)]",
                      "hover:text-[var(--ink-1)] hover:no-underline data-[state=open]:text-[var(--ink-1)] sm:py-7 sm:text-lg",
                      "[&>svg]:size-5 [&>svg]:translate-y-1 [&>svg]:text-[var(--ink-4)]",
                      "[&>svg]:transition-transform [&>svg]:duration-[240ms] [&>svg]:ease-[cubic-bezier(0.25,1,0.5,1)]",
                      "[&:hover>svg]:text-[var(--chrome)] [&[data-state=open]>svg]:text-[var(--chrome)]",
                    ].join(" ")}
                  >
                    <span className="flex min-w-0 flex-1 items-baseline">
                      <span
                        aria-hidden="true"
                        className="sec-num w-8 shrink-0 text-[0.6875rem] sm:w-10"
                      >
                        {String(index + 1).padStart(2, "0")}
                      </span>
                      <span className="min-w-0">{faq.question}</span>
                    </span>
                  </AccordionTrigger>

                  <AccordionContent className="pt-0 pb-8 pl-8 sm:pb-10 sm:pl-10">
                    <p className="animate-caption-fade max-w-[62ch] text-[0.9375rem] leading-[1.7] text-ink-2 sm:text-base">
                      {faq.answer}
                    </p>
                  </AccordionContent>
                </AccordionItem>
              </Reveal>
            ))}
          </Accordion>
        </div>
      </div>
    </section>
  )
}
