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
  label = "SmartGEO",
}: BrandLogoProps) {
  return (
    <div className={cn("flex items-center gap-3", className)}>
      <div className={cn("relative h-10 w-40 shrink-0", iconClassName)}>
        <Image
          src="/smartgeo-wordmark.png"
          alt="SmartGEO logo"
          fill
          sizes="160px"
          className="object-contain object-left"
          priority
        />
      </div>
      {showText ? (
        <span className={cn("text-xl font-semibold tracking-[-0.03em] text-foreground", textClassName)}>{label}</span>
      ) : null}
    </div>
  )
}
