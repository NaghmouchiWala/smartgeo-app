"use client"

import {
  Accordion,
  AccordionContent,
  AccordionItem,
  AccordionTrigger,
} from "@/components/ui/accordion"

const faqs = [
  {
    question: "Do you apply changes automatically?",
    answer:
      "No. SEO Master never applies changes without your explicit approval. Every recommendation passes through a validation queue where you can review, approve, or reject each action. You maintain full control over what gets deployed to your site.",
  },
  {
    question: "Which CMS platforms are supported?",
    answer:
      "We support Shopify, WooCommerce, PrestaShop, Adobe Commerce (Magento), and headless architectures like Next.js. Our API and CSV exports also allow integration with custom setups. Enterprise customers can request custom CMS connectors.",
  },
  {
    question: "How is the revenue impact calculated?",
    answer:
      "We cross-reference your Google Search Console impressions and click data with Google Analytics 4 revenue data. For each SEO issue, we estimate the traffic uplift potential based on ranking improvements and multiply by your historical conversion rate and average order value.",
  },
  {
    question: "Is this based on generative AI?",
    answer:
      "No. SEO Master uses deterministic rules and lightweight NLP for analysis—not generative AI. We don't generate content or make unpredictable changes. Every recommendation is based on established SEO best practices with transparent, explainable scoring.",
  },
]

export function FAQSection() {
  return (
    <section id="faq" className="py-20 px-4 sm:px-6 lg:px-8">
      <div className="max-w-3xl mx-auto">
        <div className="text-center mb-12">
          <h2 className="text-3xl sm:text-4xl font-bold text-foreground mb-4">
            Frequently asked questions
          </h2>
          <p className="text-lg text-muted-foreground">
            Everything you need to know about SEO Master.
          </p>
        </div>
        
        <Accordion type="single" collapsible className="w-full">
          {faqs.map((faq, index) => (
            <AccordionItem key={index} value={`item-${index}`}>
              <AccordionTrigger className="text-left text-foreground hover:text-primary">
                {faq.question}
              </AccordionTrigger>
              <AccordionContent className="text-muted-foreground">
                {faq.answer}
              </AccordionContent>
            </AccordionItem>
          ))}
        </Accordion>
      </div>
    </section>
  )
}
