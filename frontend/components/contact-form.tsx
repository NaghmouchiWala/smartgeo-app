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
      <Card className="border-border p-8 text-center sm:p-12">
        <div className="mx-auto mb-6 flex h-16 w-16 items-center justify-center rounded-full bg-accent/15">
          <CheckCircle className="h-8 w-8 text-accent" />
        </div>
        <h2 className="mb-3 text-2xl font-bold text-foreground">{copy.submitSuccessTitle}</h2>
        <p className="mx-auto max-w-md text-lg text-muted-foreground">{copy.submitSuccessSubtitle}</p>
      </Card>
    )
  }

  return (
    <div className="grid grid-cols-1 gap-10 lg:grid-cols-5 lg:gap-14">
      <div className="flex flex-col justify-center lg:col-span-2">
        <h1 className="mb-3 text-3xl font-bold tracking-tight text-foreground sm:text-4xl">{config.title}</h1>
        <p className="mb-10 text-lg text-muted-foreground">{config.subtitle}</p>

        <div className="mb-2 space-y-1">
          <h3 className="text-sm font-semibold tracking-wider text-foreground uppercase">{copy.builtFor}</h3>
        </div>
        <ul className="mt-4 space-y-4">
          {copy.qualificationItems.map((item, index) => {
            const Icon = qualificationIcons[index]
            return (
              <li key={item} className="flex items-start gap-3">
                <div className="mt-0.5 flex h-8 w-8 shrink-0 items-center justify-center rounded-lg bg-primary/10">
                  <Icon className="h-4 w-4 text-primary" />
                </div>
                <span className="pt-1 text-sm leading-relaxed text-foreground">{item}</span>
              </li>
            )
          })}
        </ul>
      </div>

      <Card className="border-border p-6 sm:p-8 lg:col-span-3">
        <form onSubmit={handleSubmit(onSubmit)} className="space-y-5">
          {submitError && <div className="rounded-md border border-destructive/30 bg-destructive/10 p-3 text-sm text-destructive">{submitError}</div>}

          <div aria-hidden="true" className="pointer-events-none absolute -left-[10000px] top-auto h-px w-px overflow-hidden">
            <Label htmlFor="faxNumber">Fax number</Label>
            <Input id="faxNumber" tabIndex={-1} autoComplete="off" {...register("faxNumber")} />
          </div>

          <div className="grid grid-cols-1 gap-4 sm:grid-cols-2">
            <div className="space-y-2">
              <Label htmlFor="firstName">{copy.labels.firstName} <span className="text-destructive">*</span></Label>
              <Input id="firstName" placeholder={copy.placeholders.firstName} {...register("firstName")} aria-invalid={!!errors.firstName} />
              {errors.firstName && <p className="text-sm text-destructive">{errors.firstName.message}</p>}
            </div>
            <div className="space-y-2">
              <Label htmlFor="lastName">{copy.labels.lastName} <span className="text-destructive">*</span></Label>
              <Input id="lastName" placeholder={copy.placeholders.lastName} {...register("lastName")} aria-invalid={!!errors.lastName} />
              {errors.lastName && <p className="text-sm text-destructive">{errors.lastName.message}</p>}
            </div>
          </div>

          <div className="space-y-2">
            <Label htmlFor="workEmail">{copy.labels.workEmail} <span className="text-destructive">*</span></Label>
            <Input id="workEmail" type="email" placeholder={copy.placeholders.workEmail} {...register("workEmail")} aria-invalid={!!errors.workEmail} />
            {errors.workEmail && <p className="text-sm text-destructive">{errors.workEmail.message}</p>}
          </div>

          <div className="space-y-2">
            <Label htmlFor="companyName">{copy.labels.companyName} <span className="text-destructive">*</span></Label>
            <Input id="companyName" placeholder={copy.placeholders.companyName} {...register("companyName")} aria-invalid={!!errors.companyName} />
            {errors.companyName && <p className="text-sm text-destructive">{errors.companyName.message}</p>}
          </div>

          <div className="space-y-2">
            <Label htmlFor="website">{copy.labels.website} <span className="text-destructive">*</span></Label>
            <Input id="website" type="url" placeholder={copy.placeholders.website} {...register("website")} aria-invalid={!!errors.website} />
            {errors.website && <p className="text-sm text-destructive">{errors.website.message}</p>}
          </div>

          <div className="grid grid-cols-1 gap-4 sm:grid-cols-2">
            <div className="space-y-2">
              <Label htmlFor="companySize">{copy.labels.companySize}</Label>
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
              <Label htmlFor="phone">{copy.labels.phone}</Label>
              <PhoneInput
                international
                defaultCountry="FR"
                value={phoneValue}
                onChange={(val) => {
                  setPhoneValue(val ?? "")
                  setPhoneError("")
                }}
                className="flex h-9 w-full rounded-md border border-input bg-transparent px-3 py-1 text-sm shadow-xs transition-[color,box-shadow] file:border-0 file:bg-transparent file:text-sm file:font-medium placeholder:text-muted-foreground focus-within:border-ring focus-within:ring-ring/50 focus-within:ring-[3px] disabled:cursor-not-allowed disabled:opacity-50"
              />
              {phoneError && <p className="text-sm text-destructive">{phoneError}</p>}
            </div>
          </div>

          <div className="space-y-2">
            <Label htmlFor="useCase">{copy.labels.useCase}</Label>
            <Textarea id="useCase" rows={3} placeholder={copy.placeholders.useCase} {...register("useCase")} />
          </div>

          <Button type="submit" size="lg" className="h-12 w-full text-base font-semibold" disabled={isSubmitting}>
            {config.buttonText}
          </Button>

          <p className="text-center text-xs text-muted-foreground">{copy.footer}</p>
        </form>
      </Card>
    </div>
  )
}
