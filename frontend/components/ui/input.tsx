import * as React from 'react'

import { cn } from '@/lib/utils'

function Input({ className, type, ...props }: React.ComponentProps<'input'>) {
  return (
    <input
      type={type}
      data-slot="input"
      className={cn(
        'file:text-foreground placeholder:text-[var(--ink-4)] selection:bg-primary selection:text-primary-foreground text-[var(--ink-1)] border-[var(--hair-2)] h-9 w-full min-w-0 rounded-md border bg-[var(--s-raised)] px-3 py-1 text-base shadow-xs transition-[color,box-shadow,border-color] duration-[var(--t-hover)] ease-[var(--e-out-quart)] outline-none file:inline-flex file:h-7 file:border-0 file:bg-transparent file:text-sm file:font-medium disabled:pointer-events-none disabled:cursor-not-allowed disabled:opacity-[0.45] md:text-sm',
        'focus-visible:border-[rgb(var(--c-chrome)/0.55)] focus-visible:ring-[rgb(var(--c-chrome)/0.28)] focus-visible:ring-[3px]',
        'aria-invalid:border-[var(--bad-line)] aria-invalid:ring-[var(--bad-line)]',
        className,
      )}
      {...props}
    />
  )
}

export { Input }
