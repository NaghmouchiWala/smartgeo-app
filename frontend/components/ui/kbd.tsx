import { cn } from '@/lib/utils'

function Kbd({ className, ...props }: React.ComponentProps<'kbd'>) {
  return (
    <kbd
      data-slot="kbd"
      className={cn(
        'kbd-key w-fit pointer-events-none inline-flex h-5 min-w-5 items-center justify-center gap-1 font-medium select-none',
        "[&_svg:not([class*='size-'])]:size-3",
        'in-data-[slot=tooltip-content]:bg-[rgb(var(--c-fg)/0.12)] in-data-[slot=tooltip-content]:text-[var(--ink-1)] in-data-[slot=tooltip-content]:border-[rgb(var(--c-fg)/0.2)]',
        className,
      )}
      {...props}
    />
  )
}

function KbdGroup({ className, ...props }: React.ComponentProps<'div'>) {
  return (
    <kbd
      data-slot="kbd-group"
      className={cn('inline-flex items-center gap-1', className)}
      {...props}
    />
  )
}

export { Kbd, KbdGroup }
