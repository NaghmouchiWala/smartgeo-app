"use client"

import { useState } from "react"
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
import {
  Select,
  SelectContent,
  SelectItem,
  SelectTrigger,
  SelectValue,
} from "@/components/ui/select"
import { Card } from "@/components/ui/card"
import { CheckCircle, Building2, Globe, Shield, Puzzle, Headphones } from "lucide-react"

const contactSchema = z.object({
  firstName: z.string().min(1, "First name is required"),
  lastName: z.string().min(1, "Last name is required"),
  workEmail: z.string().min(1, "Work email is required").email("Please enter a valid email address"),
  companyName: z.string().min(1, "Company name is required"),
  website: z.string().min(1, "Website is required").url("Please enter a valid URL (e.g. https://example.com)"),
  companySize: z.string().optional(),
  phone: z.string().optional(),
  useCase: z.string().optional(),
})

type ContactFormData = z.infer<typeof contactSchema>

interface ContactFormProps {
  mode: "sales" | "demo"
}

const modeConfig = {
  sales: {
    title: "Contact Sales",
    subtitle: "Let's discuss how AI agents can automate SEO and GEO for your organization.",
    buttonText: "Contact Sales",
    leadType: "enterprise",
    source: "pricing_enterprise",
  },
  demo: {
    title: "Request a Demo",
    subtitle: "See how AI agents automate SEO and GEO—end to end.",
    buttonText: "Request a Demo",
    leadType: "demo",
    source: "hero_demo",
  },
}

const qualificationItems = [
  { icon: Globe, text: "High-volume websites or catalogs" },
  { icon: Building2, text: "Multiple projects or brands" },
  { icon: Shield, text: "Governance & security requirements" },
  { icon: Puzzle, text: "Custom integrations and workflows" },
  { icon: Headphones, text: "Dedicated support and SLAs" },
]

export function ContactForm({ mode }: ContactFormProps) {
  const [submitted, setSubmitted] = useState(false)
  const [phoneValue, setPhoneValue] = useState<string>("")
  const [phoneError, setPhoneError] = useState("")
  const [submitError, setSubmitError] = useState("")
  const config = modeConfig[mode]

  const {
    register,
    handleSubmit,
    setValue,
    formState: { errors, isSubmitting },
  } = useForm<ContactFormData>({
    resolver: zodResolver(contactSchema),
    defaultValues: {
      companySize: "",
      phone: "",
      useCase: "",
    },
  })

  const onSubmit = async (data: ContactFormData) => {
    setSubmitError("")

    if (phoneValue && !isValidPhoneNumber(phoneValue)) {
      setPhoneError("Please enter a valid phone number")
      return
    }
    setPhoneError("")

    const payload = {
      ...data,
      phone: phoneValue || "",
      lead_type: config.leadType,
      source: config.source,
    }

    try {
      const response = await fetch("/api/contact", {
        method: "POST",
        headers: {
          "Content-Type": "application/json",
        },
        body: JSON.stringify(payload),
      })

      if (!response.ok) {
        const body = (await response.json().catch(() => null)) as { error?: string } | null
        setSubmitError(body?.error || "Unable to send your request right now. Please try again.")
        return
      }

      setSubmitted(true)
    } catch {
      setSubmitError("Network error. Please try again.")
    }
  }

  if (submitted) {
    return (
      <Card className="border-border p-8 text-center sm:p-12">
        <div className="mx-auto mb-6 flex h-16 w-16 items-center justify-center rounded-full bg-accent/15">
          <CheckCircle className="h-8 w-8 text-accent" />
        </div>
        <h2 className="mb-3 text-2xl font-bold text-foreground">
          Thanks for reaching out
        </h2>
        <p className="mx-auto max-w-md text-lg text-muted-foreground">
          Your request has been received. Our team will get back to you shortly.
        </p>
      </Card>
    )
  }

  return (
    <div className="grid grid-cols-1 gap-10 lg:grid-cols-5 lg:gap-14">
      <div className="flex flex-col justify-center lg:col-span-2">
        <h1 className="mb-3 text-3xl font-bold tracking-tight text-foreground sm:text-4xl">
          {config.title}
        </h1>
        <p className="mb-10 text-lg text-muted-foreground">
          {config.subtitle}
        </p>

        <div className="mb-2 space-y-1">
          <h3 className="text-sm font-semibold tracking-wider text-foreground uppercase">
            Built for advanced needs
          </h3>
        </div>
        <ul className="mt-4 space-y-4">
          {qualificationItems.map((item) => (
            <li key={item.text} className="flex items-start gap-3">
              <div className="mt-0.5 flex h-8 w-8 shrink-0 items-center justify-center rounded-lg bg-primary/10">
                <item.icon className="h-4 w-4 text-primary" />
              </div>
              <span className="pt-1 text-sm leading-relaxed text-foreground">{item.text}</span>
            </li>
          ))}
        </ul>
      </div>

      <Card className="border-border p-6 sm:p-8 lg:col-span-3">
        <form onSubmit={handleSubmit(onSubmit)} className="space-y-5">
          {submitError && (
            <div className="rounded-md border border-destructive/30 bg-destructive/10 p-3 text-sm text-destructive">
              {submitError}
            </div>
          )}

          <div className="grid grid-cols-1 gap-4 sm:grid-cols-2">
            <div className="space-y-2">
              <Label htmlFor="firstName">
                First name <span className="text-destructive">*</span>
              </Label>
              <Input
                id="firstName"
                placeholder="Mohamed"
                {...register("firstName")}
                aria-invalid={!!errors.firstName}
              />
              {errors.firstName && (
                <p className="text-sm text-destructive">{errors.firstName.message}</p>
              )}
            </div>
            <div className="space-y-2">
              <Label htmlFor="lastName">
                Last name <span className="text-destructive">*</span>
              </Label>
              <Input
                id="lastName"
                placeholder="Salah"
                {...register("lastName")}
                aria-invalid={!!errors.lastName}
              />
              {errors.lastName && (
                <p className="text-sm text-destructive">{errors.lastName.message}</p>
              )}
            </div>
          </div>

          <div className="space-y-2">
            <Label htmlFor="workEmail">
              Work email <span className="text-destructive">*</span>
            </Label>
            <Input
              id="workEmail"
              type="email"
              placeholder="mohamed.salah@company.com"
              {...register("workEmail")}
              aria-invalid={!!errors.workEmail}
            />
            {errors.workEmail && (
              <p className="text-sm text-destructive">{errors.workEmail.message}</p>
            )}
          </div>

          <div className="space-y-2">
            <Label htmlFor="companyName">
              Company name <span className="text-destructive">*</span>
            </Label>
            <Input
              id="companyName"
              placeholder="Acme Corp"
              {...register("companyName")}
              aria-invalid={!!errors.companyName}
            />
            {errors.companyName && (
              <p className="text-sm text-destructive">{errors.companyName.message}</p>
            )}
          </div>

          <div className="space-y-2">
            <Label htmlFor="website">
              Website / Primary domain <span className="text-destructive">*</span>
            </Label>
            <Input
              id="website"
              type="url"
              placeholder="https://example.com"
              {...register("website")}
              aria-invalid={!!errors.website}
            />
            {errors.website && (
              <p className="text-sm text-destructive">{errors.website.message}</p>
            )}
          </div>

          <div className="grid grid-cols-1 gap-4 sm:grid-cols-2">
            <div className="space-y-2">
              <Label htmlFor="companySize">Company size</Label>
              <Select
                onValueChange={(val) => setValue("companySize", val)}
              >
                <SelectTrigger id="companySize">
                  <SelectValue placeholder="Select size" />
                </SelectTrigger>
                <SelectContent>
                  <SelectItem value="1-10">1 - 10</SelectItem>
                  <SelectItem value="11-50">11 - 50</SelectItem>
                  <SelectItem value="51-200">51 - 200</SelectItem>
                  <SelectItem value="200+">200+</SelectItem>
                </SelectContent>
              </Select>
            </div>
            <div className="space-y-2">
              <Label htmlFor="phone">Phone number</Label>
              <PhoneInput
                international
                defaultCountry="TN"
                value={phoneValue}
                onChange={(val) => {
                  setPhoneValue(val ?? "")
                  setPhoneError("")
                }}
                className="flex h-9 w-full rounded-md border border-input bg-transparent px-3 py-1 text-sm shadow-xs transition-[color,box-shadow] file:border-0 file:bg-transparent file:text-sm file:font-medium placeholder:text-muted-foreground focus-within:border-ring focus-within:ring-ring/50 focus-within:ring-[3px] disabled:cursor-not-allowed disabled:opacity-50"
              />
              {phoneError && (
                <p className="text-sm text-destructive">{phoneError}</p>
              )}
            </div>
          </div>

          <div className="space-y-2">
            <Label htmlFor="useCase">Use case / Goals</Label>
            <Textarea
              id="useCase"
              rows={3}
              placeholder="Tell us what you want to automate or optimize (SEO issues, GEO visibility, integrations, scale...)."
              {...register("useCase")}
            />
          </div>

          <Button
            type="submit"
            size="lg"
            className="h-12 w-full text-base font-semibold"
            disabled={isSubmitting}
          >
            {config.buttonText}
          </Button>

          <p className="text-center text-xs text-muted-foreground">
            No spam. No commitment. We&apos;ll only use your information to contact you about your request.
          </p>
        </form>
      </Card>
    </div>
  )
}
