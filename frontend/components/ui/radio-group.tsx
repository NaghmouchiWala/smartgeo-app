'use client'

import * as React from 'react'
import * as RadioGroupPrimitive from '@radix-ui/react-radio-group'
import { CircleIcon } from 'lucide-react'

import { cn } from '@/lib/utils'

function RadioGroup({
  className,
  ...props
}: React.ComponentProps<typeof RadioGroupPrimitive.Root>) {
  return (
    <RadioGroupPrimitive.Root
      data-slot="radio-group"
      className={cn('grid gap-3', className)}
      {...props}
    />
  )
}

function RadioGroupItem({
  className,
  ...props
}: React.ComponentProps<typeof RadioGroupPrimitive.Item>) {
  return (
    <RadioGroupPrimitive.Item
      data-slot="radio-group-item"
      className={cn(
        'border-[var(--hair-2)] bg-[var(--s-raised)] text-[var(--chrome)] data-[state=checked]:bg-[var(--chrome)] data-[state=checked]:border-[var(--chrome)] data-[state=checked]:text-[var(--chrome-ink)] focus-visible:border-[rgb(var(--c-chrome)/0.55)] focus-visible:ring-[rgb(var(--c-chrome)/0.28)] aria-invalid:border-[var(--bad-line)] aria-invalid:ring-[var(--bad-line)] aspect-square size-4 shrink-0 rounded-full border shadow-xs transition-[color,box-shadow,border-color] duration-[var(--t-hover)] ease-[var(--e-out-quart)] outline-none focus-visible:ring-[3px] disabled:cursor-not-allowed disabled:opacity-[0.45]',
        className,
      )}
      {...props}
    >
      <RadioGroupPrimitive.Indicator
        data-slot="radio-group-indicator"
        className="relative flex items-center justify-center"
      >
        <CircleIcon className="fill-[var(--chrome-ink)] stroke-[var(--chrome-ink)] absolute top-1/2 left-1/2 size-2 -translate-x-1/2 -translate-y-1/2" />
      </RadioGroupPrimitive.Indicator>
    </RadioGroupPrimitive.Item>
  )
}

export { RadioGroup, RadioGroupItem }
