'use client'

import { Toaster as Sonner, ToasterProps } from 'sonner'

const Toaster = ({ ...props }: ToasterProps) => {
  return (
    <Sonner
      theme="dark"
      className="toaster group"
      style={
        {
          '--normal-bg': 'var(--s-raised-hi)',
          '--normal-text': 'var(--ink-1)',
          '--normal-border': 'var(--hair-2)',
          '--normal-bg-hover': 'rgb(var(--c-fg) / 0.08)',
          '--normal-border-hover': 'var(--hair-3)',
          '--border-radius': 'var(--r-3)',
          '--success-bg': 'color-mix(in srgb, var(--ok) 12%, var(--s-raised-hi))',
          '--success-text': 'var(--ok)',
          '--success-border': 'var(--ok-line)',
          '--warning-bg': 'color-mix(in srgb, var(--warn) 12%, var(--s-raised-hi))',
          '--warning-text': 'var(--warn)',
          '--warning-border': 'var(--warn-line)',
          '--error-bg': 'color-mix(in srgb, var(--bad) 12%, var(--s-raised-hi))',
          '--error-text': 'var(--bad)',
          '--error-border': 'var(--bad-line)',
          '--info-bg': 'color-mix(in srgb, var(--info) 12%, var(--s-raised-hi))',
          '--info-text': 'var(--info)',
          '--info-border': 'var(--info-line)',
        } as React.CSSProperties
      }
      {...props}
    />
  )
}

export { Toaster }
