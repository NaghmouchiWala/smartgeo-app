'use client'

import * as React from 'react'
import * as CheckboxPrimitive from '@radix-ui/react-checkbox'
import { CheckIcon } from 'lucide-react'

import { cn } from '@/lib/utils'

function Checkbox({
  className,
  ...props
}: React.ComponentProps<typeof CheckboxPrimitive.Root>) {
  return (
    <CheckboxPrimitive.Root
      data-slot="checkbox"
      className={cn(
        'peer border-[var(--hair-2)] bg-[var(--s-raised)] data-[state=checked]:bg-[var(--chrome)] data-[state=checked]:text-[var(--chrome-ink)] data-[state=checked]:border-[var(--chrome)] focus-visible:border-[rgb(var(--c-chrome)/0.55)] focus-visible:ring-[rgb(var(--c-chrome)/0.28)] aria-invalid:border-[var(--bad-line)] aria-invalid:ring-[var(--bad-line)] size-4 shrink-0 rounded-lg border shadow-xs transition-[color,box-shadow,border-color] duration-[var(--t-hover)] ease-[var(--e-out-quart)] outline-none focus-visible:ring-[3px] disabled:cursor-not-allowed disabled:opacity-[0.45]',
        className,
      )}
      {...props}
    >
      <CheckboxPrimitive.Indicator
        data-slot="checkbox-indicator"
        className="flex items-center justify-center text-current transition-none"
      >
        <CheckIcon className="size-3.5" />
      </CheckboxPrimitive.Indicator>
    </CheckboxPrimitive.Root>
  )
}

export { Checkbox }
