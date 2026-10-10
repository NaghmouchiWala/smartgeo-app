import * as React from 'react'

import { cn } from '@/lib/utils'

function Textarea({ className, ...props }: React.ComponentProps<'textarea'>) {
  return (
    <textarea
      data-slot="textarea"
      className={cn(
        'border-[var(--hair-2)] placeholder:text-[var(--ink-4)] text-[var(--ink-1)] focus-visible:border-[rgb(var(--c-chrome)/0.55)] focus-visible:ring-[rgb(var(--c-chrome)/0.28)] aria-invalid:border-[var(--bad-line)] aria-invalid:ring-[var(--bad-line)] flex field-sizing-content min-h-16 w-full rounded-md border bg-[var(--s-raised)] px-3 py-2 text-base shadow-xs transition-[color,box-shadow,border-color] duration-[var(--t-hover)] ease-[var(--e-out-quart)] outline-none focus-visible:ring-[3px] disabled:cursor-not-allowed disabled:opacity-[0.45] md:text-sm',
        className,
      )}
      {...props}
    />
  )
}

export { Textarea }
