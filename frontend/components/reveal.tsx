"use client"

import React, { useEffect, useRef, useState } from "react"
import { cn } from "@/lib/utils"

/**
 * Scroll-reveal primitive.
 *
 * Adds the `is-in` class the first time the element enters the viewport, then
 * unobserves it. Pair with the `.reveal`, `.reveal-scale`, `.line-mask` or
 * `.sec-kicker-rule` utilities defined in app/globals.css.
 *
 * Honours `prefers-reduced-motion` by revealing immediately.
 */

type RevealVariant = "reveal" | "reveal-scale" | "line-mask" | "rule" | "none"

const VARIANT_CLASS: Record<RevealVariant, string> = {
  reveal: "reveal",
  "reveal-scale": "reveal-scale",
  "line-mask": "line-mask",
  rule: "sec-kicker-rule",
  none: "",
}

export interface RevealProps extends React.HTMLAttributes<HTMLElement> {
  /** Which reveal utility to apply. Defaults to a fade + rise. */
  variant?: RevealVariant
  /** Stagger index; drives `--i` so siblings cascade. */
  index?: number
  /** Element to render. Defaults to `div`. */
  as?: React.ElementType
  /** Viewport ratio required before revealing. */
  threshold?: number
  /** Extra delay in ms on top of the index stagger. */
  delay?: number
  children?: React.ReactNode
}

export function Reveal({
  variant = "reveal",
  index = 0,
  as: Tag = "div",
  threshold = 0.18,
  delay,
  className,
  style,
  children,
  ...rest
}: RevealProps) {
  const ref = useRef<HTMLElement | null>(null)
  const [isIn, setIsIn] = useState(false)

  useEffect(() => {
    const node = ref.current
    if (!node || isIn) return

    // Reveal immediately when motion is reduced or IO is unavailable.
    const prefersReduced =
      typeof window !== "undefined" &&
      typeof window.matchMedia === "function" &&
      window.matchMedia("(prefers-reduced-motion: reduce)").matches

    if (prefersReduced || typeof IntersectionObserver === "undefined") {
      setIsIn(true)
      return
    }

    const observer = new IntersectionObserver(
      (entries) => {
        for (const entry of entries) {
          if (entry.isIntersecting) {
            setIsIn(true)
            observer.unobserve(entry.target)
          }
        }
      },
      { threshold, rootMargin: "0px 0px -8%" },
    )

    observer.observe(node)
    return () => observer.disconnect()
  }, [isIn, threshold])

  return (
    <Tag
      ref={ref}
      className={cn(VARIANT_CLASS[variant], isIn && "is-in", className)}
      style={
        {
          ...(index ? { "--i": index } : null),
          ...(delay !== undefined ? { transitionDelay: `${delay}ms` } : null),
          ...style,
        } as React.CSSProperties
      }
      {...rest}
    >
      {children}
    </Tag>
  )
}

/**
 * A heading line that wipes up from a mask. Each `RevealLine` is one visual line.
 */
export function RevealLine({
  index = 0,
  className,
  children,
  ...rest
}: Omit<RevealProps, "variant" | "as">) {
  return (
    <Reveal variant="line-mask" index={index} as="span" className={className} {...rest}>
      <span>{children}</span>
    </Reveal>
  )
}

/**
 * Section kicker: `01 ——— LABEL` with a rule that scales in from the left.
 */
export function SectionKicker({
  num,
  label,
  className,
}: {
  /** Omit on interstitials that sit outside the numbered 00-08 sequence. */
  num?: string
  /** Omit when the section heading already says the same thing. */
  label?: string
  className?: string
}) {
  return (
    <div className={cn("sec-kicker", className)}>
      {num ? <span className="sec-num">{num}</span> : null}
      {label ? <span>{label}</span> : null}
      <Reveal variant="rule" as="span" aria-hidden="true" />
    </div>
  )
}
