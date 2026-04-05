"use client"

import { Accordion, AccordionContent, AccordionItem, AccordionTrigger } from "@/components/ui/accordion"
import { getMarketingCopy } from "@/lib/marketing-copy"
import type { MarketingLocale } from "@/lib/marketing-locale"

type FAQSectionProps = {
  locale: MarketingLocale
}

export function FAQSection({ locale }: FAQSectionProps) {
  const copy = getMarketingCopy(locale)

  return (
    <section id="faq" className="py-20 px-4 sm:px-6 lg:px-8">
      <div className="max-w-3xl mx-auto">
        <div className="text-center mb-12">
          <h2 className="text-3xl sm:text-4xl font-bold text-foreground mb-4">{copy.faq.heading}</h2>
          <p className="text-lg text-muted-foreground">{copy.faq.subheading}</p>
        </div>

        <Accordion type="single" collapsible className="w-full">
          {copy.faq.items.map((faq, index) => (
            <AccordionItem key={faq.question} value={`item-${index}`}>
              <AccordionTrigger className="text-left text-foreground hover:text-primary">{faq.question}</AccordionTrigger>
              <AccordionContent className="text-muted-foreground">{faq.answer}</AccordionContent>
            </AccordionItem>
          ))}
        </Accordion>
      </div>
    </section>
  )
}
