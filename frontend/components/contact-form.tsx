"use client"

import { useMemo, useState } from "react"
import { useForm } from "react-hook-form"
import { zodResolver } from "@hookform/resolvers/zod"
import { z } from "zod"
import { isValidPhoneNumber } from "libphonenumber-js"
import PhoneInput from "react-phone-number-input"
import "react-phone-number-input/style.css"
import { Button } from "@/components/ui/button"
import { Input } from "@/components/ui/input"
import { Label } from "@/components/ui/label"
import { Textarea } from "@/components/ui/textarea"
import { Select, SelectContent, SelectItem, SelectTrigger, SelectValue } from "@/components/ui/select"
import { Card } from "@/components/ui/card"
import { CheckCircle, Building2, Globe, Shield, Puzzle, Headphones } from "lucide-react"
import { getPublicCopy } from "@/lib/public-copy"
import type { MarketingLocale } from "@/lib/marketing-locale"

interface ContactFormProps {
  mode: "sales" | "demo"
  locale: MarketingLocale
}

const qualificationIcons = [Globe, Building2, Shield, Puzzle, Headphones]

export function ContactForm({ mode, locale }: ContactFormProps) {
  const [submitted, setSubmitted] = useState(false)
  const [phoneValue, setPhoneValue] = useState<string>("")
  const [phoneError, setPhoneError] = useState("")
  const [submitError, setSubmitError] = useState("")
  const copy = getPublicCopy(locale).contact
  const config = copy.mode[mode]

  const contactSchema = useMemo(
    () =>
      z.object({
        firstName: z.string().min(1, copy.errors.firstNameRequired),
        lastName: z.string().min(1, copy.errors.lastNameRequired),
        workEmail: z.string().min(1, copy.errors.workEmailRequired).email(copy.errors.workEmailInvalid),
        companyName: z.string().min(1, copy.errors.companyNameRequired),
        website: z.string().min(1, copy.errors.websiteRequired).url(copy.errors.websiteInvalid),
        companySize: z.string().optional(),
        phone: z.string().optional(),
        useCase: z.string().optional(),
        faxNumber: z.string().optional(),
      }),
    [copy.errors]
  )

  type ContactFormData = z.infer<typeof contactSchema>

  const { register, handleSubmit, setValue, formState: { errors, isSubmitting } } = useForm<ContactFormData>({
    resolver: zodResolver(contactSchema),
    defaultValues: {
      companySize: "",
      phone: "",
      useCase: "",
      faxNumber: "",
    },
  })

  const onSubmit = async (data: ContactFormData) => {
    setSubmitError("")

    if (phoneValue && !isValidPhoneNumber(phoneValue)) {
      setPhoneError(copy.errors.phoneInvalid)
      return
    }
    setPhoneError("")

    const payload = {
      ...data,
      phone: phoneValue || "",
      lead_type: mode === "sales" ? "sales" : "demo",
      source: mode === "sales" ? "pricing_contact_sales" : "hero_demo",
    }

    try {
      const response = await fetch("/api/contact", {
        method: "POST",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify(payload),
      })

      if (!response.ok) {
        const body = (await response.json().catch(() => null)) as { error?: string } | null
        setSubmitError(body?.error || copy.errors.requestFailed)
        return
      }

      setSubmitted(true)
    } catch {
      setSubmitError(copy.errors.network)
    }
  }

  if (submitted) {
    return (
      <Card className="border-[var(--hair)] p-8 text-center sm:p-12">
        <div className="mx-auto mb-6 flex h-16 w-16 items-center justify-center rounded-full border border-[var(--ok-line)] bg-[var(--ok-bg)]">
          <CheckCircle className="h-8 w-8 text-[var(--ok)]" />
        </div>
        <h2 className="mb-3 text-2xl font-semibold tracking-[-0.028em] text-[var(--ink-1)]">{copy.submitSuccessTitle}</h2>
        <p className="sec-lede mx-auto max-w-md text-lg">{copy.submitSuccessSubtitle}</p>
      </Card>
    )
  }

  return (
    <div className="grid grid-cols-1 gap-10 lg:grid-cols-5 lg:gap-14">
      <div className="flex flex-col justify-center lg:col-span-2">
        <h1 className="sec-title mb-3">{config.title}</h1>
        <p className="sec-lede mb-10 text-lg">{config.subtitle}</p>

        <div className="mb-2 space-y-1">
          <h3 className="text-[0.6875rem] font-bold tracking-[0.2em] text-[var(--ink-3)] uppercase">{copy.builtFor}</h3>
        </div>
        <ul className="mt-4 space-y-4">
          {copy.qualificationItems.map((item, index) => {
            const Icon = qualificationIcons[index]
            return (
              <li key={item} className="flex items-start gap-3">
                <div className="mt-0.5 flex h-8 w-8 shrink-0 items-center justify-center rounded-[var(--r-2)] border border-[var(--hair-2)] bg-[rgb(var(--c-chrome)/0.06)]">
                  <Icon className="h-4 w-4 text-[var(--chrome)]" />
                </div>
                <span className="pt-1 text-sm leading-relaxed text-[var(--ink-2)]">{item}</span>
              </li>
            )
          })}
        </ul>
      </div>

      <Card className="border-[var(--hair)] p-6 sm:p-8 lg:col-span-3">
        <form onSubmit={handleSubmit(onSubmit)} className="space-y-5">
          {submitError && <div className="rounded-[var(--r-2)] border border-[var(--bad-line)] bg-[var(--bad-bg)] p-3 text-sm text-[var(--bad)]">{submitError}</div>}

          <div aria-hidden="true" className="pointer-events-none absolute -left-[10000px] top-auto h-px w-px overflow-hidden">
            <Label htmlFor="faxNumber">Fax number</Label>
            <Input id="faxNumber" tabIndex={-1} autoComplete="off" {...register("faxNumber")} />
          </div>

          <div className="grid grid-cols-1 gap-4 sm:grid-cols-2">
            <div className="space-y-2">
              <Label htmlFor="firstName" className="text-[var(--ink-2)]">{copy.labels.firstName} <span className="text-[var(--bad)]">*</span></Label>
              <Input id="firstName" placeholder={copy.placeholders.firstName} {...register("firstName")} aria-invalid={!!errors.firstName} />
              {errors.firstName && <p className="text-sm text-[var(--bad)]">{errors.firstName.message}</p>}
            </div>
            <div className="space-y-2">
              <Label htmlFor="lastName" className="text-[var(--ink-2)]">{copy.labels.lastName} <span className="text-[var(--bad)]">*</span></Label>
              <Input id="lastName" placeholder={copy.placeholders.lastName} {...register("lastName")} aria-invalid={!!errors.lastName} />
              {errors.lastName && <p className="text-sm text-[var(--bad)]">{errors.lastName.message}</p>}
            </div>
          </div>

          <div className="space-y-2">
            <Label htmlFor="workEmail" className="text-[var(--ink-2)]">{copy.labels.workEmail} <span className="text-[var(--bad)]">*</span></Label>
            <Input id="workEmail" type="email" placeholder={copy.placeholders.workEmail} {...register("workEmail")} aria-invalid={!!errors.workEmail} />
            {errors.workEmail && <p className="text-sm text-[var(--bad)]">{errors.workEmail.message}</p>}
          </div>

          <div className="space-y-2">
            <Label htmlFor="companyName" className="text-[var(--ink-2)]">{copy.labels.companyName} <span className="text-[var(--bad)]">*</span></Label>
            <Input id="companyName" placeholder={copy.placeholders.companyName} {...register("companyName")} aria-invalid={!!errors.companyName} />
            {errors.companyName && <p className="text-sm text-[var(--bad)]">{errors.companyName.message}</p>}
          </div>

          <div className="space-y-2">
            <Label htmlFor="website" className="text-[var(--ink-2)]">{copy.labels.website} <span className="text-[var(--bad)]">*</span></Label>
            <Input id="website" type="url" placeholder={copy.placeholders.website} {...register("website")} aria-invalid={!!errors.website} />
            {errors.website && <p className="text-sm text-[var(--bad)]">{errors.website.message}</p>}
          </div>

          <div className="grid grid-cols-1 gap-4 sm:grid-cols-2">
            <div className="space-y-2">
              <Label htmlFor="companySize" className="text-[var(--ink-2)]">{copy.labels.companySize}</Label>
              <Select onValueChange={(val) => setValue("companySize", val)}>
                <SelectTrigger id="companySize">
                  <SelectValue placeholder={copy.placeholders.companySize} />
                </SelectTrigger>
                <SelectContent>
                  {copy.companySizes.map((size) => (
                    <SelectItem key={size} value={size}>{size}</SelectItem>
                  ))}
                </SelectContent>
              </Select>
            </div>
            <div className="space-y-2">
              <Label htmlFor="phone" className="text-[var(--ink-2)]">{copy.labels.phone}</Label>
              <PhoneInput
                international
                defaultCountry="FR"
                value={phoneValue}
                onChange={(val) => {
                  setPhoneValue(val ?? "")
                  setPhoneError("")
                }}
                className="flex h-9 w-full rounded-md border border-[var(--hair-2)] bg-[var(--s-raised)] px-3 py-1 text-sm text-[var(--ink-1)] shadow-xs transition-[color,box-shadow,border-color] duration-[var(--t-hover)] ease-[var(--e-out-quart)] file:border-0 file:bg-transparent file:text-sm file:font-medium placeholder:text-[var(--ink-4)] focus-within:border-[rgb(var(--c-chrome)/0.55)] focus-within:ring-[rgb(var(--c-chrome)/0.28)] focus-within:ring-[3px] disabled:cursor-not-allowed disabled:opacity-[0.45]"
              />
              {phoneError && <p className="text-sm text-[var(--bad)]">{phoneError}</p>}
            </div>
          </div>

          <div className="space-y-2">
            <Label htmlFor="useCase" className="text-[var(--ink-2)]">{copy.labels.useCase}</Label>
            <Textarea id="useCase" rows={3} placeholder={copy.placeholders.useCase} {...register("useCase")} />
          </div>

          <Button type="submit" size="lg" className="btn-solid h-12 w-full rounded-full text-base font-semibold" disabled={isSubmitting}>
            {config.buttonText}
          </Button>

          <p className="text-center text-xs text-[var(--ink-3)]">{copy.footer}</p>
        </form>
      </Card>
    </div>
  )
}
