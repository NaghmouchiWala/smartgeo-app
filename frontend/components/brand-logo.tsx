"use client"

import Image from "next/image"
import { cn } from "@/lib/utils"

interface BrandLogoProps {
  className?: string
  iconClassName?: string
  textClassName?: string
  showText?: boolean
  label?: string
}

export function BrandLogo({
  className,
  iconClassName,
  textClassName,
  showText = false,
  label = "Click SEO",
}: BrandLogoProps) {
  return (
    <div className={cn("flex items-center gap-2", className)}>
      <div className={cn("relative h-10 w-[160px] shrink-0", iconClassName)}>
        <Image
          src="/Logo.svg"
          alt="1Click SEO logo"
          fill
          sizes="160px"
          className="object-contain object-center"
          priority
        />
      </div>
      {showText ? <span className={cn("font-semibold text-foreground text-xl", textClassName)}>{label}</span> : null}
    </div>
  )
}
